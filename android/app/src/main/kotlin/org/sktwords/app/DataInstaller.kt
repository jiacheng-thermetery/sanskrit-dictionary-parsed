package org.sktwords.app

import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.io.InputStream
import java.util.zip.ZipInputStream

/** The files of the data bundle, as scripts/prepare_assets.py lists them. */
internal class Manifest(val stamp: String, val files: Map<String, Long>) {
    val bytes: Long = files.values.sum()

    companion object {
        fun parse(text: String): Manifest {
            val lines = text.lines().filter(String::isNotEmpty)
            val stamp = lines.first().removePrefix("stamp ")
            require(Regex("[A-Za-z0-9.-]+").matches(stamp)) { "bad stamp" }
            return Manifest(stamp, lines.drop(1).associate {
                val (size, path) = it.split(" ", limit = 2)
                path to size.toLong()
            })
        }
    }
}

internal class NoSpaceException(val neededBytes: Long, val freeBytes: Long) :
    IOException("needs $neededBytes bytes, $freeBytes free")

/**
 * Unpacks the bundle into `root/<stamp>`.
 *
 * The files are written to `root/partial`, flushed to the disk, and the directory is renamed
 * when it is complete. So a directory with the name of the stamp is a whole one, however the
 * app was stopped before; anything else under [root] is a leftover and goes.
 */
internal class DataInstaller(
    private val root: File,
    private val manifest: Manifest,
    private val open: () -> InputStream,
    private val freeBytes: () -> Long = { root.usableSpace },
) {
    private val target = File(root, manifest.stamp)

    /** The directory of the unpacked files if they are all there. */
    fun installed(): File? = target.takeIf { dir ->
        manifest.files.all { (path, size) -> File(dir, path).run { isFile && length() == size } }
    }

    /** Unpacks unless that has been done; [progress] gets the share done, in per cent. */
    fun install(progress: (Int) -> Unit): File {
        root.mkdirs()
        val present = installed()
        root.listFiles().orEmpty().filter { it != present }.forEach { it.deleteRecursively() }
        if (present != null) return present

        val needed = manifest.bytes + SPARE_BYTES
        if (freeBytes() < needed) throw NoSpaceException(needed, freeBytes())
        val partial = File(root, "partial")
        try {
            unpack(partial, progress)
            if (!partial.renameTo(target)) throw IOException("cannot rename the unpacked data")
        } catch (e: IOException) {
            val full = freeBytes() < SPARE_BYTES / 4        // something else filled the disk
            partial.deleteRecursively()
            if (full) throw NoSpaceException(needed, freeBytes())
            throw e
        }
        return target
    }

    /** Forgets the unpacked files, for when they turn out to be damaged. */
    fun discard() {
        // renamed first: a half-deleted directory must not look like a whole one
        val old = File(root, "discarded")
        old.deleteRecursively()
        target.renameTo(old)
        old.deleteRecursively()
    }

    private fun unpack(into: File, progress: (Int) -> Unit) {
        val missing = manifest.files.toMutableMap()
        val buffer = ByteArray(1 shl 16)
        var done = 0L
        progress(0)
        ZipInputStream(open()).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: break
                // only the paths of the manifest, each once
                val size = missing.remove(entry.name) ?: throw IOException("unexpected ${entry.name}")
                val file = File(into, entry.name)
                file.parentFile!!.mkdirs()
                FileOutputStream(file).use { out ->
                    var written = 0L
                    while (true) {
                        val n = zip.read(buffer)            // checks the CRC at the end
                        if (n < 0) break
                        out.write(buffer, 0, n)
                        written += n
                        done += n
                        progress((done * 100 / manifest.bytes).toInt())
                    }
                    if (written != size) throw IOException("${entry.name}: $written bytes, not $size")
                    out.fd.sync()
                }
            }
        }
        if (missing.isNotEmpty()) throw IOException("missing ${missing.keys}")
    }

    companion object {
        /** Room to leave free: the page's storage and the Python files are written later. */
        const val SPARE_BYTES = 40_000_000L
    }
}
