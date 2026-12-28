package io.github.kunjan2003.traceleaf.core;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.regex.PatternSyntaxException;

/** Ad and tracker rules in EasyList format. The desktop app uses a ready-made engine; the tests compare the two. */
public final class Filters {
    private static final Set<String> KINDS = new HashSet<>(Arrays.asList("script", "image", "stylesheet", "xmlhttprequest", "subdocument", "media", "font",
            "websocket", "ping", "object", "other", "xhr", "css", "frame"));
    // Common endings under which anyone can register a name, so that a.co.in and b.co.in count as different sites.
    private static final Set<String> SHARED = new HashSet<>(Arrays.asList("co.in", "net.in", "org.in", "gov.in", "ac.in", "edu.in", "res.in", "gen.in", "firm.in", "ind.in", "nic.in",
            "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk", "com.au", "net.au", "org.au", "edu.au", "gov.au", "co.jp", "ne.jp", "or.jp", "ac.jp", "go.jp", "co.kr", "or.kr",
            "com.br", "net.br", "org.br", "com.cn", "net.cn", "org.cn", "com.tw", "com.hk", "com.sg", "com.my", "com.ph", "co.th", "co.id", "com.vn", "com.pk", "com.bd",
            "com.np", "com.lk", "com.tr", "com.mx", "com.ar", "com.co", "com.pe", "co.za", "co.nz", "co.il", "com.sa", "com.eg", "com.ng", "co.ke", "com.ua", "com.pl",
            "github.io", "blogspot.com", "web.app", "pages.dev", "vercel.app", "netlify.app", "herokuapp.com", "cloudfront.net"));

    private static final class Rule {
        String text;           // the pattern, still as written
        boolean allow, atHost, atStart, atEnd, exactCase, important;
        Boolean third;         // null: either
        Set<String> kinds, notKinds;
        List<String> on, off;  // pages it is limited to or left out on
        Pattern regex;
    }

    private final Map<String, List<Rule>> rules = new HashMap<>();
    private final Map<String, List<String>> hideOn = new HashMap<>(), showOn = new HashMap<>();
    private final Map<String, List<String>> boxes = new HashMap<>();
    private final Set<String> noGeneric = new HashSet<>(), always = new HashSet<>();
    private final Set<String> shownEverywhere = new HashSet<>();

    public Filters(Collection<String> lists) {
        for (String list : lists) for (String line : list.split("\n")) add(line.trim());
    }

    // Reading rules

    private void add(String line) {
        if (line.isEmpty() || line.startsWith("!") || line.startsWith("[Adblock")) return;
        int at = line.indexOf("##"), but = line.indexOf("#@#");
        if (but >= 0) { cosmetic(line.substring(0, but), line.substring(but + 3), true); return; }
        if (line.contains("#?#") || line.contains("#$#") || line.contains("#%#") || line.contains("#@?#") || line.contains("#@$#")) return;
        if (at >= 0) { cosmetic(line.substring(0, at), line.substring(at + 2), false); return; }
        network(line);
    }

    private static void into(Map<String, List<String>> map, String key, String value) {
        List<String> list = map.get(key);
        if (list == null) map.put(key, list = new ArrayList<>(1));
        list.add(value);
    }

    private void cosmetic(String pages, String selector, boolean show) {
        if (selector.startsWith("+js(") || selector.startsWith("^") || selector.contains(":style(") || selector.contains(":remove(")
                || selector.matches(".*:(has-text|-abp-|matches-css|upward|xpath|min-text-length|matches-path|matches-attr|matches-media|others|watch-attr).*")) return;
        if (pages.isEmpty()) {
            if (show) { shownEverywhere.add(selector); return; }
            addGeneric(selector);
            return;
        }
        boolean limited = false;
        for (String page : pages.split(",")) {
            page = page.trim().toLowerCase(Locale.ROOT);
            if (page.isEmpty() || page.endsWith(".*")) continue;
            if (page.startsWith("~")) { into(show ? hideOn : showOn, page.substring(1), selector); continue; }
            limited = true;
            into(show ? showOn : hideOn, page, selector);
        }
        if (!limited && !show) addGeneric(selector);
    }

    private void addGeneric(String selector) {
        java.util.regex.Matcher name = Pattern.compile("^[.#][\\w-]+").matcher(selector);
        if (name.find()) into(boxes, name.group(), selector); else always.add(selector);
    }

    private void network(String line) {
        Rule rule = new Rule();
        if (line.startsWith("@@")) { rule.allow = true; line = line.substring(2); }
        boolean isRegex = line.startsWith("/") && line.lastIndexOf('/') > 0 && line.matches("^/.*/(\\$.*)?$") && line.matches(".*[\\\\\\[(|{].*");
        int options = isRegex ? (line.endsWith("/") ? -1 : line.lastIndexOf("/$") + 1) : line.lastIndexOf('$');
        if (options > 0 || options == 0 && line.length() > 1) {
            boolean plain = false, page = false;
            for (String option : line.substring(options + 1).split(",")) {
                boolean not = option.startsWith("~");
                String name = (not ? option.substring(1) : option).toLowerCase(Locale.ROOT);
                if (name.equals("third-party") || name.equals("3p")) rule.third = !not;
                else if (name.equals("first-party") || name.equals("1p")) rule.third = not;
                else if (name.equals("match-case") || name.startsWith("redirect")) plain = true; // as the desktop engine does
                else if (name.equals("important")) rule.important = true;
                else if (name.startsWith("domain=") || name.startsWith("from=")) {
                    rule.on = new ArrayList<>(); rule.off = new ArrayList<>();
                    for (String where : name.substring(name.indexOf('=') + 1).split("\\|"))
                        if (where.startsWith("~")) rule.off.add(where.substring(1)); else rule.on.add(where);
                } else if (name.equals("all") || name.startsWith("_")) plain = true;
                else if (name.equals("generichide") || name.equals("ghide") || name.equals("elemhide") || name.equals("ehide")) {
                    if (rule.allow) page = true; else return;
                } else if (name.equals("document") || name.equals("doc")) {
                    if (rule.allow) return;
                    (rule.kinds = rule.kinds == null ? new HashSet<String>() : rule.kinds).add("document");
                }
                else if (name.equals("popup") || name.equals("genericblock") || name.equals("inline-script") || name.equals("inline-font")) {
                    if (!not) (rule.kinds = rule.kinds == null ? new HashSet<String>() : rule.kinds).add(name); // limits the rule to something never asked about
                }
                else if (KINDS.contains(name)) {
                    name = name.equals("xhr") ? "xmlhttprequest" : name.equals("css") ? "stylesheet" : name.equals("frame") ? "subdocument" : name;
                    if (not) (rule.notKinds = rule.notKinds == null ? new HashSet<String>() : rule.notKinds).add(name);
                    else (rule.kinds = rule.kinds == null ? new HashSet<String>() : rule.kinds).add(name);
                } else return; // rewriting and other options that only extensions can carry out
            }
            line = line.substring(0, options);
            if (page) {
                if (line.startsWith("||")) noGeneric.add(line.substring(2).replaceAll("[\\^/].*$", ""));
                return;
            }
        }
        if (isRegex) {
            try {
                rule.regex = Pattern.compile(line.substring(1, line.length() - 1), rule.exactCase ? 0 : Pattern.CASE_INSENSITIVE);
            } catch (PatternSyntaxException error) { return; }
            keep("", rule);
            return;
        }
        if (line.startsWith("||")) { rule.atHost = true; line = line.substring(2); }
        else if (line.startsWith("|")) { rule.atStart = true; line = line.substring(1); }
        if (line.endsWith("|")) { rule.atEnd = true; line = line.substring(0, line.length() - 1); }
        while (line.startsWith("*") && !rule.atHost) line = line.substring(1);
        while (line.endsWith("*")) line = line.substring(0, line.length() - 1);
        rule.text = rule.exactCase ? line : line.toLowerCase(Locale.ROOT);
        if (rule.text.isEmpty() && rule.on == null && rule.kinds == null) return;
        keep(token(rule), rule);
    }

    private void keep(String token, Rule rule) {
        List<Rule> list = rules.get(token);
        if (list == null) rules.put(token, list = new ArrayList<>(2));
        list.add(rule);
    }

    private static boolean wordy(char letter) { return letter >= 'a' && letter <= 'z' || letter >= '0' && letter <= '9' || letter == '%'; }

    /** The longest whole word that must appear in any address the rule matches, so that few rules need a full check. */
    private static String token(Rule rule) {
        String text = rule.text.toLowerCase(Locale.ROOT), best = "";
        for (int i = 0; i < text.length(); ) {
            if (!wordy(text.charAt(i))) { i++; continue; }
            int end = i;
            while (end < text.length() && wordy(text.charAt(end))) end++;
            boolean left = i > 0 ? text.charAt(i - 1) != '*' : rule.atHost || rule.atStart;
            boolean right = end < text.length() ? text.charAt(end) != '*' : rule.atEnd;
            if (left && right && end - i > best.length() && !text.substring(i, end).matches("https?|www|com")) best = text.substring(i, end);
            i = end;
        }
        return best;
    }

    // Checking

    public static String host(String url) {
        int start = url.indexOf("://");
        if (start < 0) return "";
        int end = start + 3;
        while (end < url.length() && "/?#".indexOf(url.charAt(end)) < 0) end++;
        String host = url.substring(start + 3, end);
        host = host.substring(host.lastIndexOf('@') + 1).toLowerCase(Locale.ROOT);
        return host.startsWith("[") ? host : host.replaceFirst(":\\d*$", "");
    }

    static String site(String host) {
        if (host.matches("[\\d.]+") || host.startsWith("[")) return host;
        String[] parts = host.split("\\.");
        if (parts.length <= 2) return host;
        String two = parts[parts.length - 2] + "." + parts[parts.length - 1];
        return SHARED.contains(two) ? parts[parts.length - 3] + "." + two : two;
    }

    private static boolean under(String host, String domain) { return host.equals(domain) || host.endsWith("." + domain); }

    private static boolean separator(char letter) {
        return !(letter >= 'a' && letter <= 'z' || letter >= 'A' && letter <= 'Z' || letter >= '0' && letter <= '9' || letter == '_' || letter == '-' || letter == '.' || letter == '%');
    }

    /** Does the pattern match here, with * and ^? */
    private static boolean here(String url, int at, String text, int from, boolean end) {
        while (from < text.length()) {
            char want = text.charAt(from);
            if (want == '*') {
                for (int next = at; next <= url.length(); next++) if (here(url, next, text, from + 1, end)) return true;
                return false;
            }
            if (want == '^') {
                if (at == url.length()) { from++; continue; }
                if (!separator(url.charAt(at))) return false;
            } else if (at >= url.length() || url.charAt(at) != want) return false;
            at++; from++;
        }
        return !end || at >= url.length();
    }

    private static boolean matches(Rule rule, String url, String lower, String host, String page, boolean third, String kind) {
        if (rule.third != null && rule.third != third) return false;
        if (rule.kinds != null && !rule.kinds.contains(kind) || rule.notKinds != null && rule.notKinds.contains(kind)) return false;
        if (rule.off != null) for (String domain : rule.off) if (under(page, domain)) return false;
        if (rule.on != null && !rule.on.isEmpty()) {
            boolean found = false;
            for (String domain : rule.on) if (under(page, domain) || domain.endsWith(".*") && ("." + page).contains("." + domain.substring(0, domain.length() - 1))) { found = true; break; }
            if (!found) return false;
        }
        String text = rule.exactCase ? url : lower;
        if (rule.regex != null) return rule.regex.matcher(url).find();
        if (rule.atStart) return here(text, 0, rule.text, 0, rule.atEnd);
        if (rule.atHost) {
            int start = lower.indexOf("://") + 3, end = lower.indexOf(host, start) + host.length();
            start = end - host.length();
            for (int at = start; at < end; at++) if ((at == start || lower.charAt(at - 1) == '.') && here(text, at, rule.text, 0, rule.atEnd)) return true;
            return false;
        }
        for (int at = 0; at <= text.length(); at++) if (here(text, at, rule.text, 0, rule.atEnd)) return true;
        return false;
    }

    public boolean blocks(String url, String pageUrl, String kind) {
        String lower = url.toLowerCase(Locale.ROOT), host = host(url), page = host(pageUrl);
        boolean third = !site(host).equals(site(page)), found = false, allowed = false;
        Set<String> tokens = new HashSet<>();
        tokens.add("");
        for (int i = 0; i < lower.length(); ) {
            if (!wordy(lower.charAt(i))) { i++; continue; }
            int end = i;
            while (end < lower.length() && wordy(lower.charAt(end))) end++;
            tokens.add(lower.substring(i, end));
            i = end;
        }
        for (String token : tokens) {
            List<Rule> list = rules.get(token);
            if (list == null) continue;
            for (Rule rule : list) {
                if (rule.allow ? allowed : found && !rule.important) continue;
                if (!matches(rule, url, lower, host, page, third, kind)) continue;
                if (rule.important && !rule.allow) return true;
                if (rule.allow) allowed = true; else found = true;
            }
        }
        return found && !allowed;
    }

    private static List<String> suffixes(String host) {
        List<String> found = new ArrayList<>();
        for (String part = host; ; part = part.substring(part.indexOf('.') + 1)) {
            found.add(part);
            if (!part.contains(".")) return found;
        }
    }

    private Set<String> shown(String host) {
        Set<String> found = new HashSet<>(shownEverywhere);
        for (String part : suffixes(host)) if (showOn.containsKey(part)) found.addAll(showOn.get(part));
        return found;
    }

    public boolean generic(String pageUrl) {
        for (String part : suffixes(host(pageUrl))) if (noGeneric.contains(part)) return false;
        return true;
    }

    /** Ad boxes to hide on this page straight away. */
    public Set<String> hidden(String pageUrl) {
        String host = host(pageUrl);
        Set<String> found = new HashSet<>();
        for (String part : suffixes(host)) if (hideOn.containsKey(part)) found.addAll(hideOn.get(part));
        if (generic(pageUrl)) found.addAll(always);
        found.removeAll(shown(host));
        return found;
    }

    /** General rules for class names and ids that the page uses. */
    public Set<String> hidden(String pageUrl, List<String> classes, List<String> ids) {
        if (!generic(pageUrl)) return Collections.emptySet();
        Set<String> found = new HashSet<>();
        for (String name : classes) if (boxes.containsKey("." + name)) found.addAll(boxes.get("." + name));
        for (String name : ids) if (boxes.containsKey("#" + name)) found.addAll(boxes.get("#" + name));
        found.removeAll(shown(host(pageUrl)));
        return found;
    }
}
