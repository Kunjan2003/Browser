package io.github.kunjan2003.traceleaf.core;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.net.URI;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;

/** Saved logins and keys, in the same layout as the desktop app's vault. */
public final class Vault {
    public Box box;
    public JSONObject items;

    /** Scheme, host and port. Logins are only ever offered to the exact same origin. */
    public static String origin(String url) {
        try {
            URI parts = new URI(url.replaceFirst("[?#].*$", "").replaceFirst("^([^:]+://[^/]*).*$", "$1"));
            String scheme = String.valueOf(parts.getScheme()).toLowerCase(Locale.ROOT), host = parts.getHost();
            if (host == null || !scheme.equals("http") && !scheme.equals("https")) return "";
            int usual = scheme.equals("http") ? 80 : 443;
            return scheme + "://" + host.toLowerCase(Locale.ROOT) + (parts.getPort() > 0 && parts.getPort() != usual ? ":" + parts.getPort() : "");
        } catch (Exception error) {
            return "";
        }
    }

    public boolean open() { return box != null; }

    public void lock() { box = null; items = null; }

    public static JSONObject empty() throws JSONException {
        return new JSONObject().put("logins", new JSONObject()).put("keys", new JSONObject());
    }

    private static String key(String origin, String user) { return Json.python(new JSONArray().put(origin).put(user)); }

    public boolean put(String url, String user, String password) throws JSONException {
        String origin = origin(url);
        if (origin.isEmpty() || password.isEmpty()) return false;
        items.getJSONObject("logins").put(key(origin, user), new JSONObject().put("password", password).put("t", Json.now()).put("gone", false));
        return true;
    }

    public void delete(String origin, String user) throws JSONException {
        items.getJSONObject("logins").put(key(origin, user), new JSONObject().put("password", "").put("t", Json.now()).put("gone", true));
    }

    /** Rows of {origin, user, password}; url may be null for all. */
    public List<String[]> logins(String url) throws JSONException {
        List<String[]> found = new ArrayList<>();
        String wanted = url == null ? null : origin(url);
        JSONObject logins = items.getJSONObject("logins");
        for (Iterator<String> keys = logins.keys(); keys.hasNext(); ) {
            String key = keys.next();
            JSONObject item = logins.getJSONObject(key);
            JSONArray name = new JSONArray(key);
            if (!item.getBoolean("gone") && (wanted == null || wanted.equals(name.getString(0))))
                found.add(new String[] {name.getString(0), name.getString(1), item.getString("password")});
        }
        Collections.sort(found, (a, b) -> a[0].equals(b[0]) ? a[1].compareTo(b[1]) : a[0].compareTo(b[0]));
        return found;
    }

    public String secret(String name) { return items.optJSONObject("keys") == null ? "" : items.optJSONObject("keys").optString(name, ""); }

    public void secret(String name, String value) throws JSONException { items.getJSONObject("keys").put(name, value); }

    /** The CSV that Chrome, Edge, Brave and Firefox export. */
    public int importCsv(String text) throws JSONException {
        List<List<String>> rows = Transfer.csv(text.startsWith("\uFEFF") ? text.substring(1) : text);
        if (rows.isEmpty()) return 0;
        List<String> head = new ArrayList<>();
        for (String name : rows.get(0)) head.add(name.trim().toLowerCase(Locale.ROOT));
        int url = head.indexOf("url"), user = head.indexOf("username"), password = head.indexOf("password"), added = 0;
        if (url < 0 || password < 0) return 0;
        for (List<String> row : rows.subList(1, rows.size()))
            if (row.size() > Math.max(url, password) && put(row.get(url), user >= 0 && user < row.size() ? row.get(user) : "", row.get(password))) added++;
        return added;
    }
}
