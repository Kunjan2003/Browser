package io.github.kunjan2003.traceleaf.core;

import java.io.UnsupportedEncodingException;
import java.net.URLEncoder;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** What the address bar does with typed text. The same rules as search.py. An engine is {name, keyword, template, group}. */
public final class Address {
    private static final Pattern REFUSED = Pattern.compile("^(javascript|data|file|blob|vbscript|about|chrome|view-source|traceleaf):|^[a-z][a-z0-9+.-]*://", Pattern.CASE_INSENSITIVE);
    private static final Pattern HOST = Pattern.compile("^([^\\s/:?#@]+\\.[^\\s/:?#@]+?)\\.?(?::\\d+)?(?:[/?#].*)?$", Pattern.DOTALL);
    private static final Pattern LOCAL = Pattern.compile("^localhost(?:[:/?#]|$)|^\\[::1\\](?:[:/?#]|$)", Pattern.CASE_INSENSITIVE);
    private static final Pattern IP = Pattern.compile("^(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})$");
    private static final Pattern KEYWORD = Pattern.compile("^@(\\S+)\\s+(.+)$", Pattern.DOTALL);

    private Address() { }

    public static String encode(String text) {
        try {
            return URLEncoder.encode(text, "UTF-8").replace("*", "%2A").replace("%7E", "~");
        } catch (UnsupportedEncodingException error) {
            throw new IllegalStateException(error);
        }
    }

    public static String search(String template, String query) {
        return template.replace("%s", encode(query));
    }

    public static boolean validTemplate(String template) {
        return template.split("%s", -1).length == 2 && template.matches("^https?://[^\\s/%]+/.*");
    }

    /** The address the text stands for, or null when it is a search phrase. */
    public static String site(String text) {
        if (text.matches("(?is)^https?://.*")) return text;
        if (text.matches("(?s).*\\s.*")) return null;
        if (LOCAL.matcher(text).find()) return "http://" + text;
        Matcher host = HOST.matcher(text);
        if (!host.matches()) return null;
        Matcher ip = IP.matcher(host.group(1));
        if (ip.matches()) {
            int[] part = new int[4];
            for (int i = 0; i < 4; i++) {
                part[i] = Integer.parseInt(ip.group(i + 1));
                if (part[i] > 255 || ip.group(i + 1).length() > 1 && ip.group(i + 1).startsWith("0")) return null;
            }
            // Routers and development servers on a private network rarely have TLS.
            boolean home = part[0] == 10 || part[0] == 127 || part[0] == 192 && part[1] == 168 || part[0] == 172 && part[1] >= 16 && part[1] < 32
                    || part[0] == 169 && part[1] == 254 || part[0] == 0 || part[0] >= 240 || part[0] == 198 && (part[1] == 18 || part[1] == 19);
            return (home ? "http://" : "https://") + text;
        }
        String name = host.group(1);
        if (name.substring(name.lastIndexOf('.') + 1).matches("\\d+")) return null; // 3.14 is a number, not a host
        return "https://" + text;
    }

    /** {address, search words or ""}, or null when the text is refused. */
    public static String[] resolve(String typed, List<String[]> engines, String[] chosen) {
        String text = typed.trim();
        if (text.isEmpty()) return null;
        Matcher keyword = KEYWORD.matcher(text);
        if (keyword.matches())
            for (String[] engine : engines)
                if (engine[1].equals(keyword.group(1).toLowerCase(Locale.ROOT))) {
                    String query = keyword.group(2).trim();
                    return new String[] {search(engine[2], query), query};
                }
        String site = site(text);
        if (site != null) return site.matches("(?is)^https?://[^/?#\\s]+.*") ? new String[] {site, ""} : null;
        if (REFUSED.matcher(text).find()) return null;
        return new String[] {search(chosen[2], text), text};
    }
}
