package dev.screentrans.core.update

import org.junit.jupiter.api.Test
import kotlin.test.assertEquals

class BuildInfoTest {
    @Test
    fun `null empty or broken json means a dev build`() {
        assertEquals(BuildInfo("dev", 0, false), parseBuildInfo(null))
        assertEquals(BuildInfo("dev", 0, false), parseBuildInfo(""))
        assertEquals(BuildInfo("dev", 0, false), parseBuildInfo("{broken"))
    }

    @Test
    fun `ci stamp is parsed`() {
        assertEquals(BuildInfo("abc1234", 67, true), parseBuildInfo("""{"sha":"abc1234","build":67,"signed":true}"""))
    }
}
