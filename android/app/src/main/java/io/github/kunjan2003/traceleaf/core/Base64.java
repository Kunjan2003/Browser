package io.github.kunjan2003.traceleaf.core;

/** Standard Base64, here because java.util.Base64 needs a newer Android than this code is checked against. */
public final class Base64 {
    private static final String LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

    private Base64() { }

    public static String encode(byte[] data) {
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < data.length; i += 3) {
            int left = data.length - i, bits = (data[i] & 255) << 16 | (left > 1 ? data[i + 1] & 255 : 0) << 8 | (left > 2 ? data[i + 2] & 255 : 0);
            out.append(LETTERS.charAt(bits >> 18)).append(LETTERS.charAt(bits >> 12 & 63))
                    .append(left > 1 ? LETTERS.charAt(bits >> 6 & 63) : '=').append(left > 2 ? LETTERS.charAt(bits & 63) : '=');
        }
        return out.toString();
    }

    public static byte[] decode(String text) {
        String clean = text.replace("=", "");
        byte[] out = new byte[clean.length() * 3 / 4];
        int bits = 0, held = 0, at = 0;
        for (char letter : clean.toCharArray()) {
            int value = LETTERS.indexOf(letter);
            if (value < 0) throw new IllegalArgumentException("Not Base64");
            bits = bits << 6 | value;
            if ((held += 6) >= 8) out[at++] = (byte) (bits >> (held -= 8));
        }
        return out;
    }
}
