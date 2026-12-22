import java.util.Properties
import java.util.zip.ZipFile
import org.gradle.process.ExecOperations
import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

val repo: File = rootProject.projectDir.parentFile
val python: String = providers.gradleProperty("buildPython").getOrElse("python3.13")
val abis: List<String> = providers.gradleProperty("abis").getOrElse("arm64-v8a,x86_64")
    .split(",").map(String::trim)
val dataDir: File = providers.gradleProperty("dataDir").map { File(it).absoluteFile }
    .getOrElse(repo.resolve("data"))
val appVersion: String = Regex("""(?m)^version\s*=\s*"(\d+\.\d+\.\d+)"""")
    .find(repo.resolve("pyproject.toml").readText())?.groupValues?.get(1)
    ?: error("no version = \"x.y.z\" in pyproject.toml")

/** Runs one of the scripts in android/scripts, which writes a directory of assets. */
abstract class AssetsFromScript : DefaultTask() {
    @get:Input abstract val command: ListProperty<String>
    @get:InputFiles @get:PathSensitive(PathSensitivity.RELATIVE) abstract val sources: ConfigurableFileCollection
    @get:OutputDirectory abstract val outputDir: DirectoryProperty
    @get:Inject abstract val execs: ExecOperations

    @TaskAction
    fun run() {
        execs.exec { commandLine(command.get() + listOf("--out", outputDir.get().asFile.path)) }
    }
}

android {
    namespace = "org.sktwords.app"
    compileSdk = 35
    ndkVersion = "30.0.16248370"        // only strips the native libraries

    defaultConfig {
        applicationId = "org.sktwords.app"
        minSdk = 24
        targetSdk = 35
        versionName = appVersion
        versionCode = appVersion.split(".").fold(0) { code, part -> code * 100 + part.toInt() }
        ndk { abiFilters += abis }
    }

    // android/keystore.properties: storeFile, storePassword, keyAlias, keyPassword
    val keystore = rootProject.file("keystore.properties")
    if (keystore.exists()) {
        val keys = Properties().apply { keystore.inputStream().use(::load) }
        signingConfigs.create("own") {
            storeFile = rootProject.file(keys.getProperty("storeFile"))
            storePassword = keys.getProperty("storePassword")
            keyAlias = keys.getProperty("keyAlias")
            keyPassword = keys.getProperty("keyPassword")
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            vcsInfo { include = false }
            signingConfig = signingConfigs.findByName("own") ?: signingConfigs.getByName("debug")
        }
    }
    buildFeatures { buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    androidResources { noCompress += "zip" }        // the data bundle is compressed already
    dependenciesInfo { includeInApk = false }
}

kotlin { compilerOptions { jvmTarget = JvmTarget.JVM_17 } }

// The engine: the package in the repository root, without anything else that lies there.
val enginePackage = fileTree(repo.resolve("sktwords")) { exclude("**/__pycache__/**") }
val engineDir = layout.buildDirectory.dir("engine")
val syncEngine = tasks.register<Sync>("syncEngine") {
    from(enginePackage) { into("sktwords") }
    into(engineDir)
}
// Chaquopy does not take over the task that makes a source directory, and an empty one
// is no error to it: the order is given here, and the result is checked.
tasks.configureEach {
    if (Regex("(generate|merge).*Python(Source|Sources|SourceAssets)").matches(name)) dependsOn(syncEngine)
    if (Regex("generate.*PythonSourceAssets").matches(name)) {
        doLast {
            val zip = outputs.files.asFileTree.single { it.name == "app.imy" }
            val names = ZipFile(zip).use { z -> z.entries().asSequence().map { it.name }.toList() }
            check("sktwords/mobile.pyc" in names && names.any { it.startsWith("sktwords/resources/") }) {
                "the engine is missing from $zip"
            }
        }
    }
}

chaquopy {
    defaultConfig {
        version = "3.13"
        buildPython(python)
        pip {
            options("--find-links", rootProject.file("wheels").path)
            install("vidyut==0.4.0")
        }
        pyc {
            src = true
            pip = true
        }
    }
    sourceSets.getByName("main") { srcDir(engineDir) }
}

androidComponents.onVariants { variant ->
    val name = variant.name.replaceFirstChar(Char::uppercase)
    val data = tasks.register<AssetsFromScript>("prepare${name}Data") {
        description = "Packs the data the engine reads."
        val script = rootProject.file("scripts/prepare_assets.py")
        command.set(listOf(python, script.path, "--data", dataDir.path, "--app-version", appVersion))
        sources.from(script, enginePackage, fileTree(dataDir) {
            include("vidyut/kosha/*", "vidyut/sandhi/*", "vidyut/prakriya/*", "cache/**")
        })
    }
    val licences = tasks.register<AssetsFromScript>("prepare${name}Licenses") {
        description = "Collects the licences of what the APK carries."
        val script = rootProject.file("scripts/prepare_licenses.py")
        command.set(listOf(python, script.path))
        sources.from(script, rootProject.fileTree("licenses"),
            file("src/main/assets/licenses/rust_crates.txt"),
            repo.resolve("LICENSE"), repo.resolve("NOTICE"), repo.resolve("THIRD_PARTY.md"))
    }
    variant.sources.assets?.addGeneratedSourceDirectory(data, AssetsFromScript::outputDir)
    variant.sources.assets?.addGeneratedSourceDirectory(licences, AssetsFromScript::outputDir)
}

dependencies {
    implementation("androidx.core:core:1.16.0")
    implementation("androidx.webkit:webkit:1.14.0")
    testImplementation("junit:junit:4.13.2")
}
