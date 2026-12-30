package dev.screentrans.core.backup

import org.junit.jupiter.api.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull

/** The file Android keeps SharedPreferences in. */
class PrefsXmlTest {
    @Test
    fun `every type Android writes is read`() {
        val xml = """<?xml version='1.0' encoding='utf-8' standalone='yes' ?>
<map>
    <string name="regions">[&quot;a&quot; &amp; b]&#10;Dòng hai</string>
    <string name="empty"></string>
    <int name="bubble_x" value="-12" />
    <long name="time" value="9000000000" />
    <float name="text_scale" value="1.25" />
    <boolean name="save_history" value="false" />
    <set name="ids">
        <string>one</string>
        <string>two</string>
    </set>
    <null name="gone" />
</map>
"""
        assertEquals(mapOf("regions" to "[\"a\" & b]\nDòng hai", "empty" to "", "bubble_x" to -12, "time" to 9_000_000_000L,
            "text_scale" to 1.25f, "save_history" to false, "ids" to setOf("one", "two")), PrefsXml.parse(xml.toByteArray()))
        assertEquals(emptyMap(), PrefsXml.parse("<map />".toByteArray()))
    }

    @Test
    fun `anything else is no settings file`() {
        for (bad in listOf("", "map", "<map>", "<other/>", "<map><string>x</string></map>", "<map><int name=\"a\" value=\"x\"/></map>",
            "<map><boolean name=\"a\" value=\"1\"/></map>", "<map><thing name=\"a\"/></map>",
            "<!DOCTYPE map [<!ENTITY a \"b\">]><map><string name=\"a\">&a;</string></map>")) {
            assertNull(PrefsXml.parse(bad.toByteArray()), bad)
        }
    }
}
