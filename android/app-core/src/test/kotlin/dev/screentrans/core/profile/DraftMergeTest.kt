package dev.screentrans.core.profile

import org.junit.jupiter.api.Test
import screentrans.text.TermEdit.Row
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** What the user typed meets a file that was changed elsewhere since the page read it. */
class DraftMergeTest {
    private val orlo = Row("Orlo", null)
    private val keeper = Row("Lantern Keeper", "Người giữ đèn")
    private val bell = Row("bell", "chuông", caseSensitive = false)
    private val before = listOf(orlo, keeper, bell)

    @Test
    fun `nothing changed elsewhere - exactly what was typed, unfinished rows too`() {
        val typed = listOf(Row(" Orlo", ""), Row("", "Bến"), keeper.copy(target = "Người canh đèn "), Row("", ""))
        assertEquals(typed.drop(1), mergeTerms(before, typed, before).drop(1))
        assertEquals(orlo, mergeTerms(before, typed, before).first())
    }

    @Test
    fun `added elsewhere stays, added here too`() {
        val harbour = Row("Harbour", "Bến")
        val salt = Row("Salt", null)
        assertEquals(before + salt + harbour, mergeTerms(before, before + salt, before + harbour))
    }

    @Test
    fun `changed elsewhere stays, unless it was changed here`() {
        val now = listOf(orlo.copy(target = "Ô-lô"), keeper.copy(target = "Thủ đèn"), bell)
        val typed = listOf(orlo, keeper.copy(target = "Người canh đèn"), bell.copy(target = "cái chuông"))
        assertEquals(listOf(now[0], typed[1], typed[2]), mergeTerms(before, typed, now))
    }

    @Test
    fun `deleted elsewhere is gone, unless it was changed here`() {
        val typed = listOf(orlo, keeper.copy(target = "Người canh đèn"), bell)
        assertEquals(listOf(typed[1], bell), mergeTerms(before, typed, listOf(bell)))
    }

    @Test
    fun `deleted here is gone, also when it was changed elsewhere`() {
        assertEquals(listOf(orlo), mergeTerms(before, listOf(orlo), listOf(orlo, keeper.copy(target = "Thủ đèn"), bell)))
    }

    @Test
    fun `deleted on both sides is gone`() {
        assertEquals(listOf(orlo, bell), mergeTerms(before, listOf(orlo, bell), listOf(orlo, bell)))
    }

    @Test
    fun `a term renamed here takes the place of its old name`() {
        val typed = listOf(Row("Captain Orlo", null), keeper, bell)
        assertEquals(typed, mergeTerms(before, typed, before))
    }

    @Test
    fun `the same term added on both sides is there once, as typed here, whatever its case`() {
        val typed = before + Row("harbour", "Cảng")
        assertEquals(typed, mergeTerms(before, typed, before + Row("Harbour", "Bến")))
    }

    @Test
    fun `the case rule is part of a term`() {
        assertEquals(listOf(bell.copy(caseSensitive = true)), mergeTerms(listOf(bell), listOf(bell), listOf(bell.copy(caseSensitive = true))))
    }

    @Test
    fun `notes changed elsewhere are told only when saving would lose them`() {
        assertFalse(notesChanged(before = "Mira: nữ", typed = "Mira: nữ. Tobin: bác", now = "Mira: nữ\n"))
        assertTrue(notesChanged(before = "Mira: nữ", typed = "Tobin: bác", now = "Mira: cô"))
        assertFalse(notesChanged(before = "Mira: nữ", typed = "Tobin: bác", now = "Tobin: bác "))
        assertTrue(notesChanged(before = "Mira: nữ", typed = "Tobin: bác", now = ""))
    }
}
