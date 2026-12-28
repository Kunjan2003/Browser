package io.github.kunjan2003.traceleaf.core;

import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.Node;
import org.w3c.dom.NodeList;

import java.io.IOException;
import java.net.URI;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TreeMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Reads the playlists that streaming sites use. Follows media.py, including what may not be saved. */
public final class Streams {
    public static final String[] OWN_PLAYER_ONLY = {"youtube.com", "youtube-nocookie.com", "youtu.be", "googlevideo.com", "netflix.com", "primevideo.com",
            "hotstar.com", "jiohotstar.com", "disneyplus.com", "spotify.com"};

    public static class Protected extends IOException {
        Protected() { super("This video is protected by DRM, so it plays only on its own site."); }
    }

    public static final class Quality {
        public String label, playlist, address;  // a playlist to write to a file, or the address of a plain file
        public int height;
    }

    public static final class Video {
        public String kind;
        public boolean live, locked;
        public final List<Quality> qualities = new ArrayList<>();

        public boolean canSave() { return !live && !locked; }
    }

    private Streams() { }

    public static boolean ownPlayerOnly(String host) {
        for (String site : OWN_PLAYER_ONLY) if (host.equals(site) || host.endsWith("." + site)) return true;
        return false;
    }

    static String path(String url) { return url.replaceFirst("[?#].*$", "").replaceFirst("^[^:]+://[^/]*", "").toLowerCase(Locale.ROOT); }

    /** "hls", "dash", "file" or null. */
    public static String kind(String url, boolean media) {
        String path = path(url);
        if (path.endsWith(".m3u8")) return "hls";
        if (path.endsWith(".mpd")) return "dash";
        return media && !path.matches(".*\\.(mp3|m4a|aac|ogg|oga|wav|flac|opus|ts|m4s)$") ? "file" : null;
    }

    public static boolean looksLikeFile(String url) { return path(url).matches(".*\\.(mp4|webm|m4v|mov|ogv|mkv)$"); }

    static String join(String base, String url) {
        try {
            return URI.create(base).resolve(url.trim().replace(" ", "%20")).toString();
        } catch (IllegalArgumentException error) {
            return url;
        }
    }

    static Map<String, String> attributes(String line) {
        Map<String, String> found = new TreeMap<>();
        Matcher item = Pattern.compile("([A-Z0-9-]+)=(\"[^\"]*\"|[^\",]*)").matcher(line.substring(line.indexOf(':') + 1));
        while (item.find()) found.put(item.group(1), item.group(2).replace("\"", ""));
        return found;
    }

    private static int number(String text) {
        try { return Integer.parseInt(text.trim()); } catch (RuntimeException error) { return 0; }
    }

    private static String absolute(String line, String base) {
        if (!line.startsWith("#")) return line.isEmpty() ? line : join(base, line);
        Matcher uri = Pattern.compile("URI=\"([^\"]+)\"").matcher(line);
        StringBuffer out = new StringBuffer();
        while (uri.find()) uri.appendReplacement(out, Matcher.quoteReplacement("URI=\"" + join(base, uri.group(1)) + "\""));
        return uri.appendTail(out).toString();
    }

    /** Address of one quality's own playlist, which says whether the video is live or locked. */
    public static String sample(String text, String base) {
        String[] lines = text.split("\\r?\\n");
        for (int i = 0; i < lines.length; i++)
            if (lines[i].startsWith("#EXT-X-STREAM-INF"))
                for (int k = i + 1; k < lines.length; k++) if (!lines[k].trim().isEmpty() && !lines[k].startsWith("#")) return join(base, lines[k]);
        return null;
    }

    public static void check(Video video, String text) throws Protected {
        for (String line : text.split("\\r?\\n"))
            if (line.startsWith("#EXT-X-KEY") || line.startsWith("#EXT-X-SESSION-KEY")) {
                Map<String, String> key = attributes(line);
                String method = key.containsKey("METHOD") ? key.get("METHOD") : "NONE", format = key.containsKey("KEYFORMAT") ? key.get("KEYFORMAT") : "identity";
                if (method.equals("NONE")) continue;
                if (!method.equals("AES-128") || !format.equals("identity")) throw new Protected();
                video.locked = true;
            }
        video.live = !text.contains("#EXT-X-ENDLIST");
    }

    /** sample is the text found at sample(text, base), or null when the playlist has a single quality. */
    public static Video hls(String text, String base, String sample) throws IOException {
        Video video = new Video();
        video.kind = "hls";
        List<String> lines = new ArrayList<>();
        for (String line : text.split("\\r?\\n")) if (!line.trim().isEmpty()) lines.add(line.trim());
        if (lines.isEmpty() || !lines.get(0).replace("\uFEFF", "").startsWith("#EXTM3U")) throw new IOException("That is not a video playlist.");
        TreeMap<Integer, String[]> best = new TreeMap<>(Collections.reverseOrder());
        for (int i = 0; i + 1 < lines.size(); i++) {
            if (!lines.get(i).startsWith("#EXT-X-STREAM-INF")) continue;
            Map<String, String> info = attributes(lines.get(i));
            String uri = null;
            for (int k = i + 1; k < lines.size() && uri == null; k++) if (!lines.get(k).startsWith("#")) uri = lines.get(k);
            int height = info.containsKey("RESOLUTION") ? number(info.get("RESOLUTION").replaceAll(".*x", "")) : 0;
            int rate = info.containsKey("BANDWIDTH") ? number(info.get("BANDWIDTH")) : 0;
            if (uri != null && (!best.containsKey(height) || rate >= number(best.get(height)[0]))) best.put(height, new String[] {"" + rate, lines.get(i), uri, info.get("AUDIO")});
        }
        if (best.isEmpty()) {
            check(video, text);
            Quality only = new Quality();
            only.label = "Original";
            only.address = base;
            video.qualities.add(only);
            return video;
        }
        if (best.size() > 1) best.remove(0); // a sound-only version
        check(video, sample);
        for (Map.Entry<Integer, String[]> item : best.entrySet()) {
            StringBuilder made = new StringBuilder("#EXTM3U\n#EXT-X-VERSION:7\n");
            String group = item.getValue()[3];
            for (String line : lines)
                if (group != null && line.startsWith("#EXT-X-MEDIA:") && "AUDIO".equals(attributes(line).get("TYPE")) && group.equals(attributes(line).get("GROUP-ID")))
                    made.append(absolute(line, base)).append('\n');
            made.append(item.getValue()[1].replaceAll(",(SUBTITLES|CLOSED-CAPTIONS|VIDEO)=(\"[^\"]*\"|[^\",]*)", "")).append('\n').append(join(base, item.getValue()[2])).append('\n');
            Quality quality = new Quality();
            quality.height = item.getKey();
            quality.label = quality.height > 0 ? quality.height + "p" : "Original";
            quality.playlist = made.toString();
            video.qualities.add(quality);
        }
        return video;
    }

    // DASH: one copy of the manifest for each picture size, with the other sizes taken out

    private static List<Element> children(Element parent, String name) {
        List<Element> found = new ArrayList<>();
        for (Node node = parent.getFirstChild(); node != null; node = node.getNextSibling())
            if (node instanceof Element && (name.equals(node.getLocalName()) || name.equals(node.getNodeName()))) found.add((Element) node);
        return found;
    }

    private static boolean picture(Element set, Element item) {
        return (item.getAttribute("mimeType") + " " + set.getAttribute("mimeType") + " " + set.getAttribute("contentType")).contains("video");
    }

    private static int height(Element set, Element item) { return number(item.hasAttribute("height") ? item.getAttribute("height") : set.getAttribute("height")); }

    public static Video dash(String text, String base) throws IOException {
        if (text.contains("ContentProtection")) throw new Protected();
        Video video = new Video();
        video.kind = "dash";
        Document whole = Feeds.xml(text);
        video.live = whole.getDocumentElement().getAttribute("type").equals("dynamic");
        TreeMap<Integer, Integer> best = new TreeMap<>(Collections.reverseOrder());
        for (Element period : children(whole.getDocumentElement(), "Period")) for (Element set : children(period, "AdaptationSet")) for (Element item : children(set, "Representation"))
            if (picture(set, item)) {
                int height = height(set, item), rate = number(item.getAttribute("bandwidth"));
                if (!best.containsKey(height) || best.get(height) < rate) best.put(height, rate);
            }
        if (best.isEmpty()) throw new IOException("No video was found in this playlist.");
        for (Map.Entry<Integer, Integer> size : best.entrySet()) {
            Document copy = Feeds.xml(text);
            Element root = copy.getDocumentElement();
            for (Element period : children(root, "Period")) for (Element set : children(period, "AdaptationSet")) {
                for (Element item : children(set, "Representation"))
                    if (picture(set, item) && (height(set, item) != size.getKey() || number(item.getAttribute("bandwidth")) != size.getValue())) set.removeChild(item);
                if (children(set, "Representation").isEmpty()) period.removeChild(set);
            }
            List<Element> places = children(root, "BaseURL");
            Element place = places.isEmpty() ? copy.createElementNS(root.getNamespaceURI(), "BaseURL") : places.get(0);
            place.setTextContent(places.isEmpty() ? base : join(base, place.getTextContent()));
            if (places.isEmpty()) root.insertBefore(place, root.getFirstChild());
            Quality quality = new Quality();
            quality.height = size.getKey();
            quality.label = quality.height > 0 ? quality.height + "p" : "Original";
            quality.playlist = Feeds.text(root);
            video.qualities.add(quality);
        }
        return video;
    }

    public static String fileName(String title, String ending) {
        String name = title.replaceAll("[<>:\"/\\\\|?*\\x00-\\x1f]", " ").replaceAll("\\s+", " ").replaceAll("^[ .]+|[ .]+$", "");
        return (name.isEmpty() ? "video" : name.substring(0, Math.min(100, name.length()))) + ending;
    }
}
