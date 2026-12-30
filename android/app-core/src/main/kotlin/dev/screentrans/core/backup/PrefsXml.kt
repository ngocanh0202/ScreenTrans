package dev.screentrans.core.backup

import org.w3c.dom.Element
import org.xml.sax.InputSource
import org.xml.sax.helpers.DefaultHandler
import java.io.StringReader
import javax.xml.parsers.DocumentBuilderFactory

/** The file Android keeps SharedPreferences in: `<map>` with one element per value. */
object PrefsXml {
    /** The values by name (String, Int, Long, Float, Boolean or a Set of String); null when [data] is no such file. */
    fun parse(data: ByteArray): Map<String, Any>? = try {
        val text = data.toString(Charsets.UTF_8)
        require("<!DOCTYPE" !in text)  // Android writes none; its entities could grow without end
        val builder = DocumentBuilderFactory.newInstance().newDocumentBuilder()
        builder.setErrorHandler(DefaultHandler())  // the default one prints the text
        val root = builder.parse(InputSource(StringReader(text))).documentElement
        require(root.tagName == "map")
        buildMap {
            for (e in root.elements()) {
                require(e.hasAttribute("name"))
                value(e)?.let { put(e.getAttribute("name"), it) }
            }
        }
    } catch (e: Exception) {  // not told why: the message would hold a value
        null
    }

    private fun value(e: Element): Any? {
        val v = e.getAttribute("value")
        return when (e.tagName) {
            "string" -> e.textContent
            "int" -> v.toInt()
            "long" -> v.toLong()
            "float" -> v.toFloat()
            "boolean" -> v.toBooleanStrict()
            "set" -> e.elements().map { require(it.tagName == "string"); it.textContent }.toSet()
            "null" -> null
            else -> throw IllegalArgumentException()
        }
    }

    private fun Element.elements(): List<Element> =
        (0 until childNodes.length).mapNotNull { childNodes.item(it) as? Element }
}
