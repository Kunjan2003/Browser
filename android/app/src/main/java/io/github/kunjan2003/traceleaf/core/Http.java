package io.github.kunjan2003.traceleaf.core;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Map;

/** Small web requests, away from the pages themselves. */
public final class Http {
    public static class Failed extends IOException {
        public final int code;
        public final String body;

        Failed(int code, String body) {
            super("The server answered " + code + ".");
            this.code = code;
            this.body = body;
        }
    }

    private Http() { }

    public static byte[] get(String url, Map<String, String> headers, int limit) throws IOException { return ask(url, headers, null, limit, true); }

    /** With follow off a redirect is an error, so that a key never travels to another server. */
    public static byte[] ask(String url, Map<String, String> headers, byte[] body, int limit, boolean follow) throws IOException {
        if (!url.matches("(?is)https?://.*")) throw new IOException("Not a web address");
        HttpURLConnection link = (HttpURLConnection) new URL(url).openConnection();
        try {
            link.setInstanceFollowRedirects(follow);
            link.setConnectTimeout(20000);
            link.setReadTimeout(body == null ? 30000 : 180000);
            link.setRequestProperty("User-Agent", "Mozilla/5.0 Traceleaf");
            if (headers != null) for (Map.Entry<String, String> header : headers.entrySet()) link.setRequestProperty(header.getKey(), header.getValue());
            if (body != null) {
                link.setDoOutput(true);
                link.getOutputStream().write(body);
            }
            int code = link.getResponseCode();
            if (code >= 300) {
                InputStream problem = link.getErrorStream();
                throw new Failed(code, problem == null ? "" : new String(read(problem, 100000), "UTF-8"));
            }
            return read(link.getInputStream(), limit);
        } finally {
            link.disconnect();
        }
    }

    public static byte[] read(InputStream in, int limit) throws IOException {
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] part = new byte[16384];
            for (int size; (size = in.read(part)) > 0; ) {
                if (out.size() + size > limit) throw new IOException("The answer is larger than expected.");
                out.write(part, 0, size);
            }
            return out.toByteArray();
        } finally {
            in.close();
        }
    }
}
