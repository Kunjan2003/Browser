package io.github.kunjan2003.traceleaf.core;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Bookmark files and CSV, as in transfer.py. */
public final class Transfer {
    private static final Pattern LINK = Pattern.compile("<a\\s[^>]*?href\\s*=\\s*(\"([^\"]*)\"|'([^']*)')[^>]*>(.*?)(?=</a|<a\\s|$)", Pattern.CASE_INSENSITIVE | Pattern.DOTALL);

    private Transfer() { }

    public static String escape(String text) {
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\"", "&quot;").replace("'", "&#x27;");
    }

    public static String unescape(String text) {
        Matcher number = Pattern.compile("&#(x?)([0-9a-fA-F]{1,6});").matcher(text);
        StringBuffer out = new StringBuffer();
        while (number.find()) {
            int code;
            try { code = Integer.parseInt(number.group(2), number.group(1).isEmpty() ? 10 : 16); } catch (NumberFormatException error) { code = 0xFFFD; }
            number.appendReplacement(out, Matcher.quoteReplacement(new String(Character.toChars(Character.isValidCodePoint(code) && code > 0 ? code : 0xFFFD))));
        }
        number.appendTail(out);
        String[][] names = {{"&lt;", "<"}, {"&gt;", ">"}, {"&quot;", "\""}, {"&apos;", "'"}, {"&nbsp;", "\u00A0"}, {"&rsquo;", "\u2019"}, {"&lsquo;", "\u2018"},
                {"&rdquo;", "\u201D"}, {"&ldquo;", "\u201C"}, {"&ndash;", "\u2013"}, {"&mdash;", "\u2014"}, {"&hellip;", "\u2026"}, {"&amp;", "&"}};
        String result = out.toString();
        for (String[] name : names) result = result.replace(name[0], name[1]);
        return result;
    }

    /** Rows of {address, title}. */
    public static List<String[]> readBookmarks(String html) {
        List<String[]> found = new ArrayList<>();
        Matcher link = LINK.matcher(html);
        while (link.find()) {
            String url = unescape(link.group(2) != null ? link.group(2) : link.group(3));
            if (!url.matches("(?i)https?://[^/\\s]+.*")) continue;
            String title = unescape(link.group(4).replaceAll("<[^>]*>", "")).replaceAll("[\\s\u00A0]+", " ").trim();
            found.add(new String[] {url, title.isEmpty() ? url : title});
        }
        return found;
    }

    public static String writeBookmarks(List<String[]> rows) {
        StringBuilder out = new StringBuilder("<!DOCTYPE NETSCAPE-Bookmark-file-1>\n<META HTTP-EQUIV=\"Content-Type\" CONTENT=\"text/html; charset=UTF-8\">\n"
                + "<TITLE>Bookmarks</TITLE>\n<H1>Bookmarks</H1>\n<DL><p>\n");
        for (int i = 0; i < rows.size(); i++)
            out.append(i > 0 ? "\n" : "").append("    <DT><A HREF=\"").append(escape(rows.get(i)[0])).append("\">").append(escape(rows.get(i)[1])).append("</A>");
        return out.append("\n</DL><p>\n").toString();
    }

    public static List<List<String>> csv(String text) {
        List<List<String>> rows = new ArrayList<>();
        List<String> row = new ArrayList<>();
        StringBuilder field = new StringBuilder();
        boolean quoted = false;
        for (int i = 0; i < text.length(); i++) {
            char letter = text.charAt(i);
            if (quoted) {
                if (letter != '"') field.append(letter);
                else if (i + 1 < text.length() && text.charAt(i + 1) == '"') { field.append('"'); i++; }
                else quoted = false;
            } else if (letter == '"' && field.length() == 0) quoted = true;
            else if (letter == ',') { row.add(field.toString()); field.setLength(0); }
            else if (letter == '\n' || letter == '\r') {
                if (field.length() > 0 || !row.isEmpty()) { row.add(field.toString()); rows.add(row); row = new ArrayList<>(); field.setLength(0); }
            } else field.append(letter);
        }
        if (field.length() > 0 || !row.isEmpty()) { row.add(field.toString()); rows.add(row); }
        return rows;
    }
}
