package io.github.kunjan2003.traceleaf.core;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.Iterator;

/** Joins copies of the shared data: the newest change wins and removals are remembered. The same rules as sync.py. */
public final class Sync {
    private Sync() { }

    public static JSONObject item(String when, boolean gone, Object value) throws JSONException {
        return new JSONObject().put("t", when).put("gone", gone).put("value", value);
    }

    public static JSONObject merge(JSONObject... states) throws JSONException {
        JSONObject merged = new JSONObject();
        for (JSONObject state : states)
            for (Iterator<String> kinds = state.keys(); kinds.hasNext(); ) {
                String kind = kinds.next();
                if (!merged.has(kind)) merged.put(kind, new JSONObject());
                JSONObject target = merged.getJSONObject(kind), items = state.getJSONObject(kind);
                for (Iterator<String> keys = items.keys(); keys.hasNext(); ) {
                    String key = keys.next();
                    JSONObject item = items.getJSONObject(key), old = target.optJSONObject(key);
                    if (old == null || newer(item, old)) target.put(key, item);
                }
            }
        return merged;
    }

    private static boolean newer(JSONObject item, JSONObject old) throws JSONException {
        int order = item.getString("t").compareTo(old.getString("t"));
        return order != 0 ? order > 0 : Json.python(item).compareTo(Json.python(old)) > 0;
    }
}
