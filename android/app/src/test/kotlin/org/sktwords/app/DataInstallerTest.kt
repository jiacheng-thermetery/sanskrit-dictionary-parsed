package org.sktwords.app

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import kotlin.random.Random

class DataInstallerTest {
    @get:Rule val folder = TemporaryFolder()

    private val files = mapOf(
        "vidyut/kosha/a.fst" to Random(1).nextBytes(300_000),
        "cache/stems/b.tab" to Random(2).nextBytes(200_000),
        "cache/empty" to ByteArray(0),
    )
    private lateinit var root: File

    @Before
    fun setUp() {
        root = File(folder.root, "data")
    }

    private fun manifest(stamp: String = "0.1.0-aa") =
        Manifest.parse("stamp $stamp\n" + files.entries.joinToString("") { "${it.value.size} ${it.key}\n" })

    private fun zip(files: Map<String, ByteArray> = this.files): ByteArray {
        val out = ByteArrayOutputStream()
        ZipOutputStream(out).use { zip ->
            files.forEach { (name, body) ->
                zip.putNextEntry(ZipEntry(name))
                zip.write(body)
            }
        }
        return out.toByteArray()
    }

    private fun installer(bundle: ByteArray = zip(), stamp: String = "0.1.0-aa", free: Long = 1L shl 40) =
        DataInstaller(root, manifest(stamp), { ByteArrayInputStream(bundle) }, { free })

    private fun check(dir: File) {
        files.forEach { (name, body) -> assertArrayEquals(body, File(dir, name).readBytes()) }
        assertEquals(listOf(dir), root.listFiles()!!.toList())
    }

    @Test
    fun unpacksOnceAndReportsProgress() {
        val seen = mutableListOf<Int>()
        check(installer().install(seen::add))
        assertEquals(0, seen.first())
        assertEquals(100, seen.last())
        assertEquals(seen.sorted(), seen)
        val again = DataInstaller(root, manifest(), { throw AssertionError("opened again") })
        check(again.install { throw AssertionError("unpacked again") })
    }

    @Test
    fun newStampReplacesTheOldFiles() {
        installer().install {}
        check(installer(stamp = "0.2.0-bb").install {})
    }

    @Test
    fun startsOverAfterBeingKilledHalfway() {
        class Killed : Error()
        assertThrows(Killed::class.java) { installer().install { if (it > 60) throw Killed() } }
        assertTrue(File(root, "partial/vidyut/kosha/a.fst").isFile)
        assertEquals(null, installer().installed())
        check(installer().install {})
    }

    @Test
    fun repairsMissingAndCutFiles() {
        val dir = installer().install {}
        File(dir, "cache/empty").delete()
        check(installer().install {})
        File(dir, "cache/stems/b.tab").writeBytes(ByteArray(5))
        check(installer().install {})
        installer().discard()
        assertFalse(dir.exists())
        check(installer().install {})
    }

    @Test
    fun saysHowMuchSpaceItNeeds() {
        val e = assertThrows(NoSpaceException::class.java) { installer(free = 1000).install {} }
        assertEquals(1000, e.freeBytes)
        assertEquals(500_000 + DataInstaller.SPARE_BYTES, e.neededBytes)
        assertEquals(0, root.listFiles()!!.size)
    }

    @Test
    fun refusesADamagedBundle() {
        val good = zip()
        val broken = good.clone().also { it[150_000] = (it[150_000] + 1).toByte() }
        val cut = good.copyOf(good.size / 2)
        val extra = zip(files + ("../outside" to ByteArray(3)))
        val short = zip(files - "cache/empty")
        for (bundle in listOf(broken, cut, extra, short)) {
            assertThrows(IOException::class.java) { installer(bundle).install {} }
            assertEquals(0, root.listFiles()!!.size)
        }
        assertFalse(File(folder.root, "outside").exists())
    }
}
