package io.github.kunjan2003.traceleaf;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;

import io.github.kunjan2003.traceleaf.core.Box;
import io.github.kunjan2003.traceleaf.core.Http;
import io.github.kunjan2003.traceleaf.core.Json;
import io.github.kunjan2003.traceleaf.core.Sync;
import io.github.kunjan2003.traceleaf.core.Vault;

/** Everything the app remembers, on this phone only. */
final class Store {
    private static Store only;
    final SharedPreferences prefs;
    final Context context;
    final Vault vault = new Vault();
    Box syncBox;
    JSONObject otherDevices = new JSONObject();
    private final Map<String, String> assets = new HashMap<>();

    static synchronized Store get(Context context) {
        if (only == null) only = new Store(context.getApplicationContext());
        return only;
    }

    private Store(Context context) {
        this.context = context;
        prefs = context.getSharedPreferences("browser", Context.MODE_PRIVATE);
        // The first version kept bookmarks and history as bare addresses.
        for (String name : new String[] {"bookmarks", "history"}) {
            JSONArray old = list(name);
            if (old.length() == 0 || old.opt(0) instanceof JSONArray) continue;
            JSONArray rows = new JSONArray();
            for (int i = 0; i < old.length(); i++) rows.put(new JSONArray().put(old.optString(i)).put(old.optString(i)).put(0).put(1));
            put(name, rows);
        }
    }

    synchronized String asset(String name) {
        if (!assets.containsKey(name))
            try (InputStream in = context.getAssets().open(name)) {
                assets.put(name, new String(Http.read(in, 4 << 20), "UTF-8"));
            } catch (IOException error) {
                throw new IllegalStateException(error);
            }
        return assets.get(name);
    }

    boolean on(String name, boolean usual) { return prefs.getBoolean("on." + name, usual); }

    void on(String name, Boolean value) { prefs.edit().putBoolean("on." + name, value).apply(); }

    String text(String name, String usual) { return prefs.getString(name, usual); }

    void keep(String name, String value) { prefs.edit().putString(name, value).apply(); }

    JSONArray list(String name) {
        try { return new JSONArray(prefs.getString(name, "[]")); } catch (JSONException error) { return new JSONArray(); }
    }

    JSONObject object(String name) {
        try { return new JSONObject(prefs.getString(name, "{}")); } catch (JSONException error) { return new JSONObject(); }
    }

    void put(String name, Object value) { prefs.edit().putString(name, value.toString()).apply(); }

    static List<JSONArray> rows(JSONArray list) {
        List<JSONArray> rows = new ArrayList<>();
        for (int i = 0; i < list.length(); i++) if (list.optJSONArray(i) != null) rows.add(list.optJSONArray(i));
        return rows;
    }

    private void put(String name, List<JSONArray> rows) {
        JSONArray list = new JSONArray();
        for (JSONArray row : rows) list.put(row);
        put(name, list);
    }

    // Search engines: {name, keyword, template, group}

    List<String[]> engines() {
        List<String[]> found = new ArrayList<>();
        try {
            for (JSONArray list : new JSONArray[] {new JSONArray(asset("engines.json")), list("engines")})
                for (JSONArray row : rows(list)) found.add(new String[] {row.optString(0), row.optString(1), row.optString(2), row.optString(3)});
        } catch (JSONException error) {
            throw new IllegalStateException(error);
        }
        return found;
    }

    String[] engine() {
        List<String[]> all = engines();
        String name = text("engine", "DuckDuckGo");
        for (String[] engine : all) if (engine[0].equals(name)) return engine;
        return all.get(0);
    }

    // Bookmarks {address, title} and history {address, title, time, visits}

    boolean marked(String url) {
        for (JSONArray row : rows(list("bookmarks"))) if (row.optString(0).equals(url)) return true;
        return false;
    }

    void mark(String url, String title, boolean gone, String when) {
        List<JSONArray> rows = rows(list("bookmarks"));
        for (Iterator<JSONArray> each = rows.iterator(); each.hasNext(); ) if (each.next().optString(0).equals(url)) each.remove();
        if (!gone) rows.add(0, new JSONArray().put(url).put(title));
        put("bookmarks", rows);
        changed("bookmark", url, gone, when);
    }

    /** Add many at once, as an import does. */
    void mark(List<String[]> found) throws JSONException {
        List<JSONArray> rows = rows(list("bookmarks"));
        java.util.Set<String> known = new java.util.HashSet<>();
        for (JSONArray row : rows) known.add(row.optString(0));
        JSONObject changes = object("changes"), marks = changes.optJSONObject("bookmark") == null ? new JSONObject() : changes.getJSONObject("bookmark");
        for (String[] one : found)
            if (known.add(one[0])) {
                rows.add(new JSONArray().put(one[0]).put(one[1]));
                marks.put(one[0], new JSONObject().put("t", Json.now()).put("gone", false));
            }
        put("bookmarks", rows);
        put("changes", changes.put("bookmark", marks));
    }

    void changed(String kind, String key, boolean gone, String when) {
        JSONObject changes = object("changes");
        try {
            JSONObject items = changes.optJSONObject(kind);
            if (items == null) changes.put(kind, items = new JSONObject());
            items.put(key, new JSONObject().put("t", when == null ? Json.now() : when).put("gone", gone));
        } catch (JSONException error) {
            throw new IllegalStateException(error);
        }
        put("changes", changes);
    }

    void visit(String url, String title) {
        List<JSONArray> rows = rows(list("history"));
        int visits = 1;
        for (Iterator<JSONArray> each = rows.iterator(); each.hasNext(); ) {
            JSONArray row = each.next();
            if (row.optString(0).equals(url)) { visits = row.optInt(3) + 1; each.remove(); }
        }
        rows.add(0, new JSONArray().put(url).put(title).put(System.currentTimeMillis()).put(visits));
        put("history", rows.subList(0, Math.min(500, rows.size())));
    }

    void forget(String url) {
        List<JSONArray> rows = rows(list("history"));
        for (Iterator<JSONArray> each = rows.iterator(); each.hasNext(); ) if (each.next().optString(0).equals(url)) each.remove();
        put("history", rows);
    }

    // Vault

    boolean hasVault() { return prefs.contains("vault"); }

    void saveVault() throws Exception { put("vault", vault.box.seal(vault.items)); }

    // Sync: the same file as the desktop app

    JSONObject collect(String device, JSONArray tabs) throws JSONException {
        JSONObject changes = object("changes"), bookmarks = new JSONObject(), settings = new JSONObject();
        for (JSONArray row : rows(list("bookmarks"))) bookmarks.put(row.optString(0), Sync.item("", false, row.optString(1)));
        JSONObject marks = changes.optJSONObject("bookmark");
        if (marks != null)
            for (Iterator<String> keys = marks.keys(); keys.hasNext(); ) {
                String key = keys.next();
                JSONObject change = marks.getJSONObject(key);
                if (change.getBoolean("gone")) bookmarks.put(key, Sync.item(change.getString("t"), true, ""));
                else if (bookmarks.has(key)) bookmarks.getJSONObject(key).put("t", change.getString("t"));
            }
        JSONObject set = changes.optJSONObject("setting");
        for (String name : new String[] {"engines", "engine"})
            if (prefs.contains(name)) settings.put(name, Sync.item(set != null && set.has(name) ? set.getJSONObject(name).getString("t") : "", false, name.equals("engine") ? text(name, "") : list(name)));
        return new JSONObject().put("bookmarks", bookmarks).put("settings", settings).put("logins", vault.items.getJSONObject("logins"))
                .put("tabs", new JSONObject().put(device, Sync.item(Json.now(), false, tabs)));
    }

    void apply(JSONObject state, String device) throws Exception {
        JSONObject marks = state.optJSONObject("bookmarks"), settings = state.optJSONObject("settings");
        if (marks != null) {
            // Written once, since a full list can hold thousands.
            JSONArray rows = new JSONArray();
            JSONObject changes = object("changes"), times = new JSONObject();
            for (Iterator<String> keys = marks.keys(); keys.hasNext(); ) {
                String url = keys.next();
                JSONObject item = marks.getJSONObject(url);
                if (!item.getBoolean("gone")) rows.put(new JSONArray().put(url).put(item.optString("value")));
                times.put(url, new JSONObject().put("t", item.getString("t")).put("gone", item.getBoolean("gone")));
            }
            put("bookmarks", rows);
            put("changes", changes.put("bookmark", times));
        }
        if (settings != null)
            for (String name : new String[] {"engines", "engine"})
                if (settings.has(name)) {
                    keep(name, settings.getJSONObject(name).get("value").toString());
                    changed("setting", name, false, settings.getJSONObject(name).getString("t"));
                }
        vault.items.put("logins", state.optJSONObject("logins") == null ? new JSONObject() : state.getJSONObject("logins"));
        saveVault();
        otherDevices = new JSONObject(state.optJSONObject("tabs") == null ? "{}" : state.getJSONObject("tabs").toString());
        otherDevices.remove(device);
    }
}
