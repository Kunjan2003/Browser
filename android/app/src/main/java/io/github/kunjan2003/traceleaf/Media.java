package io.github.kunjan2003.traceleaf;

import android.content.Context;
import android.net.Uri;
import android.webkit.CookieManager;
import android.webkit.WebSettings;

import androidx.annotation.OptIn;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.datasource.DataSource;
import androidx.media3.datasource.DefaultDataSource;
import androidx.media3.datasource.DefaultHttpDataSource;
import androidx.media3.datasource.ResolvingDataSource;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import io.github.kunjan2003.traceleaf.core.Http;
import io.github.kunjan2003.traceleaf.core.Streams;

/** The video that the player shows, and how to ask for it: as the page would, with its cookies and referring address. */
final class Media {
    static Media current;

    String title, page, agent, address;
    CookieManager cookies;
    Streams.Video video;

    static final class Seen {
        String page, kind, url, asker;
        long at = System.currentTimeMillis();
    }

    private static String origin(String url) { return url.replaceFirst("^(https?://[^/?#]+).*$", "$1"); }

    Map<String, String> headers(String url) {
        Map<String, String> found = new HashMap<>();
        boolean same = origin(page).equals(origin(url));
        found.put("User-Agent", agent);
        if (page.startsWith("http://") || url.startsWith("https://")) found.put("Referer", same ? page.replaceFirst("#.*$", "") : origin(page) + "/");
        if (!same) found.put("Origin", origin(page));
        String held = cookies.getCookie(url);
        if (held != null) found.put("Cookie", held);
        return found;
    }

    private String text(String url) throws IOException { return new String(Http.get(url, headers(url), 4 << 20), "UTF-8"); }

    static Media resolve(Context context, String title, String page, CookieManager cookies, List<Seen> seen, List<String[]> sources) throws IOException {
        Media media = new Media();
        media.title = title;
        media.page = page;
        media.cookies = cookies;
        media.agent = WebSettings.getDefaultUserAgent(context);
        Map<String, Streams.Quality> files = new HashMap<>();
        List<String> playlists = new ArrayList<>(), plain = new ArrayList<>();
        for (String[] source : sources) {
            String kind = Streams.kind(source[1], true);
            if ("file".equals(kind)) {
                Streams.Quality quality = new Streams.Quality();
                Matcher size = Pattern.compile("(?<!\\d)(\\d{3,4})p?(?!\\d)").matcher(source[0]), named = Pattern.compile("(?<!\\d)(\\d{3,4})p(?![a-z0-9])").matcher(source[1]);
                quality.height = size.find() ? Integer.parseInt(size.group(1)) : named.find() ? Integer.parseInt(named.group(1)) : 0;
                if (quality.height < 100 || quality.height > 4320) quality.height = 0;
                quality.label = quality.height > 0 ? quality.height + "p" : source[0].isEmpty() ? "Original" : source[0];
                quality.address = source[1];
                files.put(source[1], quality);
            } else if (kind != null) playlists.add(source[1]);
        }
        if (!files.isEmpty()) {
            media.video = new Streams.Video();
            media.video.kind = "file";
            media.video.qualities.addAll(files.values());
            Collections.sort(media.video.qualities, (a, b) -> b.height - a.height);
            return media;
        }
        for (Seen item : seen) if (item.kind.equals("file")) plain.add(item.url); else playlists.add(item.url);
        IOException problem = null;
        Media fallback = null;
        HashSet<String> done = new HashSet<>();
        for (int i = playlists.size() - 1; i >= 0 && done.size() < 8; i--) {
            String url = playlists.get(i);
            if (!done.add(url)) continue;
            try {
                String text = media.text(url), sample = Streams.sample(text, url);
                boolean dash = "dash".equals(Streams.kind(url, false));
                Media found = new Media();
                found.title = title; found.page = page; found.cookies = cookies; found.agent = media.agent; found.address = url;
                found.video = dash ? Streams.dash(text, url) : Streams.hls(text, url, sample == null ? null : media.text(sample));
                if (dash || sample != null) return found;
                if (fallback == null) fallback = found; // one quality's own playlist; keep looking for the full one
            } catch (Streams.Protected error) {
                throw error;
            } catch (IOException error) {
                problem = error;
            }
        }
        if (fallback != null) return fallback;
        if (!plain.isEmpty()) {
            Streams.Quality quality = new Streams.Quality();
            quality.label = "Original";
            quality.address = plain.get(plain.size() - 1);
            media.video = new Streams.Video();
            media.video.kind = "file";
            media.video.qualities.add(quality);
            return media;
        }
        throw problem != null ? problem : new IOException("No video was found on this page.");
    }

    /** Where to read one quality from: a web address, or a small playlist file that holds just that quality. */
    Uri place(Context context, Streams.Quality quality) throws IOException {
        if (quality.playlist == null) return Uri.parse(quality.address);
        File file = new File(context.getCacheDir(), "quality-" + quality.playlist.hashCode() + (video.kind.equals("dash") ? ".mpd" : ".m3u8"));
        try (FileOutputStream out = new FileOutputStream(file)) { out.write(quality.playlist.getBytes("UTF-8")); }
        return Uri.fromFile(file);
    }

    @OptIn(markerClass = UnstableApi.class)
    DataSource.Factory sources(Context context) {
        DefaultHttpDataSource.Factory web = new DefaultHttpDataSource.Factory().setUserAgent(agent).setAllowCrossProtocolRedirects(false);
        // Headers are worked out for every address, so cookies go only to the site they belong to.
        return new DefaultDataSource.Factory(context, new ResolvingDataSource.Factory(web, spec -> spec.withAdditionalHeaders(headers(spec.uri.toString()))));
    }
}
