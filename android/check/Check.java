import io.github.kunjan2003.traceleaf.core.*;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/** Answers questions from tests/test_android_core.py, one JSON line each, so that it can compare the two apps. */
public class Check {
    static Filters filters;

    static List<String> list(JSONArray items) throws Exception {
        List<String> found = new ArrayList<>();
        for (int i = 0; i < items.length(); i++) found.add(items.getString(i));
        return found;
    }

    static JSONArray sorted(java.util.Collection<String> items) { List<String> found = new ArrayList<>(items); Collections.sort(found); return new JSONArray(found); }

    static Object rows(List<String[]> rows) { JSONArray out = new JSONArray(); for (String[] row : rows) out.put(new JSONArray(Arrays.asList(row))); return out; }

    static Object video(Streams.Video video) throws Exception {
        JSONArray qualities = new JSONArray();
        for (Streams.Quality quality : video.qualities) qualities.put(new JSONArray().put(quality.label).put(quality.height).put(quality.playlist == null ? quality.address : quality.playlist));
        return new JSONObject().put("live", video.live).put("locked", video.locked).put("qualities", qualities);
    }

    static Object answer(String what, JSONArray in) throws Exception {
        switch (what) {
            case "resolve": {
                List<String[]> engines = new ArrayList<>();
                JSONArray all = in.getJSONArray(1);
                for (int i = 0; i < all.length(); i++) engines.add(list(all.getJSONArray(i)).toArray(new String[0]));
                String[] found = Address.resolve(in.getString(0), engines, engines.get(1));
                return found == null ? JSONObject.NULL : found[0];
            }
            case "template": return Address.validTemplate(in.getString(0));
            case "seal": return new Box(in.getString(0), null, in.getInt(1)).seal(in.getJSONObject(2));
            case "open": return Box.forSealed(in.getString(0), in.getJSONObject(1)).open(in.getJSONObject(1));
            case "origin": return Vault.origin(in.getString(0));
            case "vault": {
                Vault vault = new Vault();
                vault.items = Vault.empty();
                int count = vault.importCsv(in.getString(0));
                return new JSONObject().put("count", count).put("rows", rows(vault.logins(null))).put("keys", vault.items.getJSONObject("logins").names());
            }
            case "merge": return Sync.merge(in.getJSONObject(0), in.getJSONObject(1));
            case "json": return Json.python(in.get(0));
            case "read_bookmarks": return rows(Transfer.readBookmarks(in.getString(0)));
            case "write_bookmarks": {
                List<String[]> all = new ArrayList<>();
                for (int i = 0; i < in.getJSONArray(0).length(); i++) all.add(list(in.getJSONArray(0).getJSONArray(i)).toArray(new String[0]));
                return Transfer.writeBookmarks(all);
            }
            case "lists": filters = new Filters(list(in)); return true;
            case "blocks": {
                JSONArray out = new JSONArray();
                for (int i = 0; i < in.length(); i++) { JSONArray ask = in.getJSONArray(i); out.put(filters.blocks(ask.getString(0), ask.getString(1), ask.getString(2))); }
                return out;
            }
            case "hidden": return sorted(filters.hidden(in.getString(0)));
            case "boxes": return sorted(filters.hidden(in.getString(0), list(in.getJSONArray(1)), list(in.getJSONArray(2))));
            case "hls": return video(Streams.hls(in.getString(0), in.getString(1), in.isNull(2) ? null : in.getString(2)));
            case "sample": return Streams.sample(in.getString(0), in.getString(1));
            case "dash": return video(Streams.dash(in.getString(0), in.getString(1)));
            case "kind": return String.valueOf(Streams.kind(in.getString(0), in.getBoolean(1)));
            case "name": return Streams.fileName(in.getString(0), ".mp4");
            case "own": return Streams.ownPlayerOnly(in.getString(0));
            case "feed": return new JSONArray(Feeds.read(in.getString(0), "Dummy"));
            case "explore": return Feeds.explore(in.getJSONArray(0), in.getLong(1), in.getString(2));
            case "weather": return Feeds.weather(in.getString(0), in.getJSONObject(1), in.getString(2), in.getString(3));
            case "step": return Ai.step(in.getString(0), in.getJSONObject(1));
            case "describe": return Ai.describe(in.getJSONObject(0), in.getJSONObject(1));
            case "page": return Ai.pageMessage(in.getJSONObject(0), in.getString(1), 60000);
            case "chat": return Ai.chat(in.getJSONObject(0), in.getString(1), in.getString(2), in.getJSONArray(3));
            case "rules": return new JSONArray().put(Ai.READ_RULES).put(Ai.ACT_RULES).put(new JSONArray(Arrays.asList(Streams.OWN_PLAYER_ONLY)));
            default: throw new IllegalArgumentException(what);
        }
    }

    public static void main(String[] arguments) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
        java.io.PrintStream out = new java.io.PrintStream(System.out, true, "UTF-8");
        for (String line; (line = in.readLine()) != null; ) {
            JSONArray ask = new JSONArray(line);
            JSONObject reply = new JSONObject();
            try { reply.put("ok", answer(ask.getString(0), ask.getJSONArray(1))); } catch (Throwable error) { reply.put("error", error.getClass().getSimpleName() + ": " + error.getMessage()); }
            out.println(reply);
        }
    }
}
