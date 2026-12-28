package io.github.kunjan2003.traceleaf.core;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.NamedNodeMap;
import org.w3c.dom.Node;
import org.w3c.dom.NodeList;
import org.xml.sax.InputSource;
import org.xml.sax.SAXException;

import java.io.IOException;
import java.io.StringReader;
import java.text.ParseException;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

import javax.xml.parsers.DocumentBuilderFactory;
import javax.xml.parsers.ParserConfigurationException;

/** News, weather and daily picks for the home page. The sources come from home.json, which both apps read. */
public final class Feeds {
    private Feeds() { }

    static Document xml(String text) throws IOException {
        if (text.contains("<!ENTITY")) throw new IOException("Unsafe feed");
        try {
            DocumentBuilderFactory factory = DocumentBuilderFactory.newInstance();
            factory.setNamespaceAware(true);
            return factory.newDocumentBuilder().parse(new InputSource(new StringReader(text.trim())));
        } catch (ParserConfigurationException | SAXException error) {
            throw new IOException("That page is not readable.");
        }
    }

    static String text(Element node) {
        StringBuilder out = new StringBuilder("<").append(node.getNodeName());
        NamedNodeMap attributes = node.getAttributes();
        boolean named = false;
        for (int i = 0; i < attributes.getLength(); i++) {
            named |= attributes.item(i).getNodeName().equals("xmlns");
            out.append(' ').append(attributes.item(i).getNodeName()).append("=\"").append(Transfer.escape(attributes.item(i).getNodeValue())).append('"');
        }
        if (!named && node.getNamespaceURI() != null && node.getParentNode() instanceof Document && !node.getNodeName().contains(":"))
            out.append(" xmlns=\"").append(Transfer.escape(node.getNamespaceURI())).append('"');
        out.append('>');
        for (Node child = node.getFirstChild(); child != null; child = child.getNextSibling())
            if (child instanceof Element) out.append(text((Element) child));
            else if (child.getNodeType() == Node.TEXT_NODE || child.getNodeType() == Node.CDATA_SECTION_NODE) out.append(Transfer.escape(child.getNodeValue()));
        return out.append("</").append(node.getNodeName()).append('>').toString();
    }

    private static String child(Element item, String name) {
        for (Node node = item.getFirstChild(); node != null; node = node.getNextSibling()) if (name.equals(node.getNodeName())) return node.getTextContent().trim();
        return "";
    }

    static long when(String text) {
        for (String pattern : new String[] {"EEE, dd MMM yyyy HH:mm:ss Z", "EEE, dd MMM yyyy HH:mm:ss zzz"})
            try { return new SimpleDateFormat(pattern, Locale.ENGLISH).parse(text).getTime() / 1000; } catch (ParseException ignored) { }
        return 0;
    }

    public static List<JSONObject> read(String text, String source) throws IOException, JSONException {
        List<JSONObject> found = new ArrayList<>();
        NodeList items = xml(text).getElementsByTagName("item");
        for (int i = 0; i < items.getLength(); i++) {
            Element item = (Element) items.item(i);
            String title = Transfer.unescape(child(item, "title")), link = child(item, "link"), picture = "";
            if (title.isEmpty() || !link.matches("https?://.*")) continue;
            int widest = -1;
            for (String name : new String[] {"thumbnail", "content"}) {
                NodeList pictures = item.getElementsByTagNameNS("http://search.yahoo.com/mrss/", name);
                for (int k = 0; k < pictures.getLength(); k++) {
                    Element node = (Element) pictures.item(k);
                    int width = node.getAttribute("width").matches("\\d{1,6}") ? Integer.parseInt(node.getAttribute("width")) : 0;
                    if (width > widest && node.getAttribute("url").matches("https?://.*")) { widest = width; picture = node.getAttribute("url"); }
                }
            }
            String about = Transfer.unescape(child(item, "description")).replaceAll("<[^>]*>", " ").replaceAll("\\s+", " ").trim();
            found.add(new JSONObject().put("title", title.substring(0, Math.min(200, title.length()))).put("link", link).put("source", source)
                    .put("image", picture.replace("/ace/standard/240/", "/ace/standard/480/")).put("when", when(child(item, "pubDate"))).put("about", about.substring(0, Math.min(180, about.length()))));
        }
        return found;
    }

    /** Newest first from each source, taking turns so that no source crowds out the rest. */
    public static JSONArray mix(List<List<JSONObject>> lists) throws JSONException {
        JSONArray mixed = new JSONArray();
        Set<String> seen = new HashSet<>();
        for (List<JSONObject> list : lists) Collections.sort(list, (a, b) -> Long.compare(b.optLong("when"), a.optLong("when")));
        for (int row = 0; row < 16; row++)
            for (List<JSONObject> list : lists)
                if (row < list.size() && mixed.length() < 24 && seen.add(list.get(row).getString("link"))) mixed.put(list.get(row));
        return mixed;
    }

    public static JSONObject weather(String city, JSONObject sky, String places, String forecast) throws IOException, JSONException {
        JSONArray found = new JSONObject(new String(Http.get(places + "?name=" + Address.encode(city) + "&count=1", null, 1 << 20), "UTF-8")).optJSONArray("results");
        if (found == null || found.length() == 0) throw new IOException("No place called " + city + " was found.");
        JSONObject place = found.getJSONObject(0);
        JSONObject data = new JSONObject(new String(Http.get(forecast + "?latitude=" + place.getDouble("latitude") + "&longitude=" + place.getDouble("longitude")
                + "&current=temperature_2m,weather_code&daily=temperature_2m_max,temperature_2m_min&timezone=auto&forecast_days=1", null, 1 << 20), "UTF-8"));
        JSONObject now = data.getJSONObject("current"), day = data.getJSONObject("daily");
        JSONArray look = sky.optJSONArray(String.valueOf(now.getInt("weather_code")));
        return new JSONObject().put("city", place.getString("name")).put("now", Math.round(now.getDouble("temperature_2m"))).put("icon", look == null ? "🌡️" : look.getString(0))
                .put("text", look == null ? "" : look.getString(1)).put("high", Math.round(day.getJSONArray("temperature_2m_max").getDouble(0)))
                .put("low", Math.round(day.getJSONArray("temperature_2m_min").getDouble(0))).put("at", System.currentTimeMillis() / 1000);
    }

    /** day counts from 1 January of year 1, as Python's date.toordinal() does. */
    public static JSONArray explore(JSONArray all, long day, String today) throws JSONException {
        JSONArray picks = new JSONArray();
        for (int step = 0; step < 6; step++) {
            JSONArray pick = new JSONArray(all.getJSONArray((int) ((day * 6 + step) % all.length())).toString());
            if (pick.getString(1).equals("On this day")) pick.put(3, "https://en.wikipedia.org/wiki/" + today);
            picks.put(pick);
        }
        return picks;
    }
}
