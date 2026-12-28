package io.github.kunjan2003.traceleaf.core;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Iterator;
import java.util.Locale;
import java.util.TimeZone;
import java.util.TreeSet;

/** Writes JSON and times exactly as the desktop app does, since sync compares them as text. */
public final class Json {
    private Json() { }

    public static String now() {
        SimpleDateFormat format = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS", Locale.ROOT);
        format.setTimeZone(TimeZone.getTimeZone("UTC"));
        return format.format(new Date()) + "000+00:00";
    }

    /** The text that Python's json.dumps(value, sort_keys=True) gives. */
    public static String python(Object value) {
        StringBuilder out = new StringBuilder();
        write(value, out);
        return out.toString();
    }

    private static void write(Object value, StringBuilder out) {
        try {
            if (value instanceof JSONObject) {
                TreeSet<String> names = new TreeSet<>();
                for (Iterator<String> keys = ((JSONObject) value).keys(); keys.hasNext(); ) names.add(keys.next());
                out.append('{');
                for (String name : names) {
                    if (out.charAt(out.length() - 1) != '{') out.append(", ");
                    text(name, out);
                    write(((JSONObject) value).get(name), out.append(": "));
                }
                out.append('}');
            } else if (value instanceof JSONArray) {
                out.append('[');
                for (int i = 0; i < ((JSONArray) value).length(); i++) write(((JSONArray) value).get(i), i > 0 ? out.append(", ") : out);
                out.append(']');
            } else if (value instanceof String) text((String) value, out);
            else out.append(value == null ? "null" : value.toString());
        } catch (JSONException error) {
            throw new IllegalStateException(error);
        }
    }

    private static void text(String value, StringBuilder out) {
        out.append('"');
        for (char letter : value.toCharArray()) {
            int special = "\"\\\n\r\t\b\f".indexOf(letter);
            if (special >= 0) out.append('\\').append("\"\\nrtbf".charAt(special));
            else if (letter < 32 || letter > 126) out.append(String.format("\\u%04x", (int) letter));
            else out.append(letter);
        }
        out.append('"');
    }
}
