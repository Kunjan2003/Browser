package io.github.kunjan2003.traceleaf;

import android.net.Uri;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.math.BigInteger;
import java.security.MessageDigest;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.Set;

import io.github.kunjan2003.traceleaf.core.Address;
import io.github.kunjan2003.traceleaf.core.Feeds;
import io.github.kunjan2003.traceleaf.core.Filters;
import io.github.kunjan2003.traceleaf.core.Http;

/** Fills in the desktop app's own home page and carries out what is tapped on it, as start.py does. */
final class HomePage {
    private static final long FRESH = 1800;
    private final MainActivity app;
    private final Store store;
    private final JSONObject shared;
    private final Set<String> fetching = new HashSet<>();
    private final JSONObject failed = new JSONObject();

    HomePage(MainActivity app) {
        this.app = app;
        store = app.store;
        try { shared = new JSONObject(store.asset("home.json")); } catch (JSONException error) { throw new IllegalStateException(error); }
    }

    private static long now() { return System.currentTimeMillis() / 1000; }

    JSONArray shortcuts() { return store.prefs.contains("shortcuts") ? store.list("shortcuts") : shared.optJSONArray("shortcuts"); }

    private String icon(String url) {
        String saved = store.text("icon." + Filters.host(url), "");
        return saved.isEmpty() ? "" : "data:image/png;base64," + saved;
    }

    void fill() { for (Tab tab : app.tabs) if (tab.home()) fill(tab); }

    void fill(Tab tab) {
        try {
            JSONObject data = new JSONObject().put("engine", store.engine()[0]).put("private", tab.hidden);
            if (!tab.hidden) {
                String topic = store.text("topic", "Top");
                JSONObject news = store.object("news"), saved = news.optJSONObject(topic), report = store.prefs.contains("weather") ? store.object("weather") : null;
                boolean show = store.on("news", true);
                JSONArray shortcuts = new JSONArray(), recent = new JSONArray(), topics = new JSONArray();
                Set<String> hosts = new HashSet<>();
                for (JSONArray row : Store.rows(shortcuts())) {
                    hosts.add(Filters.host(row.optString(1)));
                    shortcuts.put(new JSONArray().put(row.optString(0)).put(row.optString(1)).put(icon(row.optString(1))));
                }
                for (JSONArray row : Store.rows(store.list("history")))
                    if (recent.length() < 4 && hosts.add(Filters.host(row.optString(0)))) recent.put(new JSONArray().put(row.optString(1)).put(row.optString(0)).put(icon(row.optString(0))));
                for (Iterator<String> names = shared.getJSONObject("feeds").keys(); names.hasNext(); ) topics.put(names.next());
                long day = (System.currentTimeMillis() + java.util.TimeZone.getDefault().getOffset(System.currentTimeMillis())) / 86400000 + 719163;
                data.put("shortcuts", shortcuts).put("recent", recent).put("topics", topics).put("topic", topic).put("weather", report == null ? JSONObject.NULL : report)
                        .put("explore", Feeds.explore(shared.getJSONArray("explore"), day, new SimpleDateFormat("MMMM_d", Locale.ENGLISH).format(new Date()))).put("tips", shared.getJSONArray("tips"))
                        .put("news", !show ? JSONObject.NULL : saved == null ? new JSONArray() : saved.getJSONArray("items"))
                        .put("note", saved != null ? "" : fetching.contains(topic) || failed.optLong(topic) == 0 ? "Getting today's news…" : "News could not be loaded. Check your internet connection.");
                if (show && !fetching.contains(topic) && now() - Math.max(saved == null ? 0 : saved.optLong("at"), failed.optLong(topic)) > FRESH) fetchNews(topic);
                if (report != null && !fetching.contains("weather") && now() - Math.max(report.optLong("at"), failed.optLong("weather")) > FRESH) fetchWeather(report.optString("city"));
            }
            tab.web.evaluateJavascript("window.traceleaf && traceleaf(" + data + ")", null);
        } catch (JSONException error) {
            throw new IllegalStateException(error);
        }
    }

    private String picture(String url) {
        if (url.isEmpty()) return "";
        try {
            String name = new BigInteger(1, MessageDigest.getInstance("SHA-256").digest(url.getBytes("UTF-8"))).toString(16);
            File file = new File(app.getCacheDir(), "news/" + name);
            if (!file.exists()) {
                byte[] data = Http.get(url, null, 2 << 20);
                file.getParentFile().mkdirs();
                try (FileOutputStream out = new FileOutputStream(file)) { out.write(data); }
            }
            return MainActivity.HOME.replace("home.html", "news/" + name);
        } catch (Exception error) {
            return "";
        }
    }

    private void fetchNews(String topic) {
        fetching.add(topic);
        app.work(() -> {
            List<List<JSONObject>> lists = new ArrayList<>();
            for (JSONArray feed : Store.rows(shared.getJSONObject("feeds").getJSONArray(topic)))
                try { lists.add(Feeds.read(new String(Http.get(feed.getString(1), null, 3 << 20), "UTF-8"), feed.getString(0))); } catch (IOException ignored) { }
            JSONArray items = Feeds.mix(lists);
            if (items.length() == 0) throw new IOException("No news source could be reached.");
            for (int i = 0; i < items.length(); i++) items.getJSONObject(i).put("image", picture(items.getJSONObject(i).optString("image")));
            return items;
        }, (items, error) -> {
            fetching.remove(topic);
            try {
                if (error != null) failed.put(topic, now());
                else store.put("news", store.object("news").put(topic, new JSONObject().put("at", now()).put("items", items)));
            } catch (JSONException ignored) { }
            fill();
        });
    }

    private void fetchWeather(String city) {
        fetching.add("weather");
        app.work(() -> Feeds.weather(city, shared.getJSONObject("sky"), "https://geocoding-api.open-meteo.com/v1/search", "https://api.open-meteo.com/v1/forecast"), (report, error) -> {
            fetching.remove("weather");
            if (error != null) {
                try { failed.put("weather", now()); } catch (JSONException ignored) { }
                app.toast(String.valueOf(error.getMessage()));
            } else store.put("weather", report);
            fill();
        });
    }

    void action(Tab tab, Uri url) {
        String name = url.getQueryParameterNames().iterator().next(), value = url.getQueryParameter(name);
        if (value == null) return;
        switch (name) {
            case "q": app.go(tab, value); break;
            case "open": if (value.matches("https?://.*")) app.load(tab, value); break;
            case "tab": if (value.matches("https?://.*")) app.open(value, tab.hidden); break;
            case "topic": store.keep("topic", value); fill(); break;
            case "remove": {
                JSONArray kept = new JSONArray();
                for (JSONArray row : Store.rows(shortcuts())) if (!row.optString(1).equals(value)) kept.put(row);
                store.put("shortcuts", kept);
                fill();
                break;
            }
            case "do":
                switch (value) {
                    case "news": store.on("news", !store.on("news", true)); fill(); break;
                    case "shortcut": addShortcut(); break;
                    case "weather":
                        app.prompt("Weather", "Your city (leave empty to remove the weather)", store.object("weather").optString("city"), false, city -> {
                            if (!city.trim().isEmpty()) fetchWeather(city.trim());
                            else { store.prefs.edit().remove("weather").apply(); tab.web.reload(); }
                        });
                        break;
                    case "passwords": app.panels.passwords(); break;
                    case "bookmarks": app.panels.importBookmarks(); break;
                    case "ai": app.panels.showAi(); break;
                    case "sync": app.panels.sync(); break;
                    default:
                }
                break;
            default:
        }
    }

    private void addShortcut() {
        app.prompt("Add shortcut", "Web address", "", false, text -> {
            String url = Address.site(text.trim());
            if (url == null) { app.toast("Enter a web address, such as example.com."); return; }
            String guess = Filters.host(url).replaceFirst("^www\\.", "").split("\\.")[0];
            app.prompt("Add shortcut", "Name", guess.substring(0, 1).toUpperCase(Locale.ROOT) + guess.substring(1), false, name -> {
                JSONArray rows = shortcuts();
                rows.put(new JSONArray().put(name.trim().isEmpty() ? guess : name.trim()).put(url));
                store.put("shortcuts", rows);
                fill();
            });
        });
    }
}
