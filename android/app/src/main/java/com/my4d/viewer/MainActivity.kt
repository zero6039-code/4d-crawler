package com.my4d.viewer

import android.app.Activity
import android.app.AlertDialog
import android.app.DownloadManager
import android.content.ActivityNotFoundException
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.Settings
import android.view.ViewGroup
import android.window.OnBackInvokedCallback
import android.window.OnBackInvokedDispatcher
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import androidx.core.content.FileProvider
import java.io.File
import java.io.FileOutputStream

class MainActivity : Activity() {

    companion object {
        private const val START_URL = "https://my4d.vercel.app"
        private const val OFFLINE_HTML = """
<html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{font-family:sans-serif;background:#0f172a;color:#e2e8f0;text-align:center;padding:30vh 24px 0}
button{margin-top:20px;padding:12px 28px;border:0;border-radius:8px;background:#f59e0b;font-size:16px}</style></head>
<body><h3>暂时无法连接</h3><p>请检查网络后重试</p>
<button onclick="location.href='https://my4d.vercel.app'">重试</button></body></html>
        """
        private const val ALLOWED_HOST = "my4d.vercel.app"
        private const val VERSION_URL = "https://my4d.vercel.app/version.json"
        private const val MAX_VERSION_JSON = 4096
        private val EXTERNAL_SCHEMES = setOf("https", "http", "mailto", "tel")
    }

    private lateinit var webView: WebView
    private var downloadId = -1L
    private var expectedSha256: String? = null
    private var receiverRegistered = false
    private var pendingInstallUri: Uri? = null
    private var backCallback: Any? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        webView = WebView(this)
        setContentView(webView)

        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
        }

        webView.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(
                view: WebView?,
                request: WebResourceRequest?
            ): Boolean {
                val uri = request?.url ?: return true
                val allowed = uri.scheme == "https" && uri.host == ALLOWED_HOST
                if (allowed) return false
                if (uri.scheme in EXTERNAL_SCHEMES) {
                    try {
                        startActivity(Intent(Intent.ACTION_VIEW, uri))
                    } catch (_: ActivityNotFoundException) {
                    }
                }
                return true
            }

            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                (view.parent as? ViewGroup)?.removeView(view)
                view.destroy()
                this@MainActivity.recreate()
                return true
            }

            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                if (!request.isForMainFrame) return
                view.loadDataWithBaseURL(null, OFFLINE_HTML, "text/html", "utf-8", null)
            }
        }

        if (Build.VERSION.SDK_INT >= 33) {
            val cb = object : OnBackInvokedCallback {
                override fun onBackInvoked() {
                    if (webView.canGoBack()) webView.goBack() else finish()
                }
            }
            backCallback = cb
            onBackInvokedDispatcher.registerOnBackInvokedCallback(
                OnBackInvokedDispatcher.PRIORITY_DEFAULT, cb)
        }
        webView.loadUrl(START_URL)
        checkUpdate()
    }

    private fun checkUpdate() {
        Thread {
            var conn: HttpURLConnection? = null
            try {
                conn = (URL(VERSION_URL).openConnection() as HttpURLConnection).apply {
                    connectTimeout = 5000
                    readTimeout = 5000
                    instanceFollowRedirects = false
                }
                if (conn.responseCode != HttpURLConnection.HTTP_OK) return@Thread
                val text = conn.inputStream.bufferedReader().use { it.readText() }
                if (text.length > MAX_VERSION_JSON) return@Thread
                val json = JSONObject(text)
                val sha = json.getString("sha256").lowercase()
                val url = Uri.parse(json.getString("apkUrl"))
                val valid = url.scheme == "https" && url.host == ALLOWED_HOST &&
                    url.path?.endsWith(".apk") == true && Regex("^[0-9a-f]{64}$").matches(sha)
                if (valid && json.getLong("versionCode") > installedVersionCode()) {
                    runOnUiThread {
                        if (!isFinishing && !isDestroyed) showUpdateDialog(url, sha)
                    }
                }
            } catch (_: Exception) {
            } finally {
                conn?.disconnect()
            }
        }.start()
    }

    @Suppress("DEPRECATION")
    private fun installedVersionCode(): Long {
        val info = packageManager.getPackageInfo(packageName, 0)
        return if (Build.VERSION.SDK_INT >= 28) info.longVersionCode else info.versionCode.toLong()
    }

    @Suppress("DEPRECATION")
    private fun signedByUs(apk: java.io.File): Boolean {
        val same = if (Build.VERSION.SDK_INT >= 28) {
            val flags = PackageManager.GET_SIGNING_CERTIFICATES
            val theirs = packageManager.getPackageArchiveInfo(apk.path, flags)?.signingInfo?.apkContentsSigners ?: return false
            val mine = packageManager.getPackageInfo(packageName, flags).signingInfo?.apkContentsSigners ?: return false
            theirs.toSet() == mine.toSet()
        } else {
            val flags = PackageManager.GET_SIGNATURES
            val theirs = packageManager.getPackageArchiveInfo(apk.path, flags)?.signatures ?: return false
            val mine = packageManager.getPackageInfo(packageName, flags).signatures ?: return false
            theirs.toSet() == mine.toSet()
        }
        return same
    }

    private fun showUpdateDialog(url: Uri, sha256: String) {
        AlertDialog.Builder(this)
            .setTitle("新版本可用")
            .setMessage("检测到新版本，是否下载更新？")
            .setPositiveButton("更新") { _, _ ->
            getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS)?.absolutePath?.let { path: String ->
                java.io.File(path, "my4d-update.apk").delete()
            }
                expectedSha256 = sha256
                val req = DownloadManager.Request(url).apply {
                    setTitle("my4d 更新")
                    setDescription("正在下载新版本")
                    setMimeType("application/vnd.android.package-archive")
                    setDestinationInExternalFilesDir(
                        this@MainActivity,
                        Environment.DIRECTORY_DOWNLOADS,
                        "my4d-update.apk"
                    )
                    setNotificationVisibility(
                        DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED
                    )
                }
                downloadId = (getSystemService(DOWNLOAD_SERVICE) as DownloadManager).enqueue(req)
                registerDownloadReceiver()
            }
            .setNegativeButton("取消", null)
            .show()
    }

    private fun registerDownloadReceiver() {
        if (receiverRegistered) return
        val filter = IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE)
        if (Build.VERSION.SDK_INT >= 33) {
            registerReceiver(downloadDone, filter, Context.RECEIVER_NOT_EXPORTED)
        } else {
            @Suppress("DEPRECATION")
            registerReceiver(downloadDone, filter)
        }
        receiverRegistered = true
    }

    private val downloadDone = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            if (intent.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, -1L) != downloadId) return
            val dm = getSystemService(DOWNLOAD_SERVICE) as DownloadManager
            val src = dm.getUriForDownloadedFile(downloadId) ?: return
            val priv = java.io.File(cacheDir, "updates").apply { mkdirs() }.resolve("my4d-update.apk")
            val hex = try {
                val md = MessageDigest.getInstance("SHA-256")
                contentResolver.openInputStream(src)!!.use { input ->
                    priv.outputStream().use { out ->
                        val buf = ByteArray(8192)
                        while (true) {
                            val n = input.read(buf)
                            if (n < 0) break
                            md.update(buf, 0, n)
                            out.write(buf, 0, n)
                        }
                    }
                }
                md.digest().joinToString("") { "%02x".format(it) }
            } catch (_: Exception) { null }
            dm.remove(downloadId)
            if (hex == null || hex != expectedSha256 || !signedByUs(priv)) {
                priv.delete()
                expectedSha256 = null
                if (!isFinishing && !isDestroyed) {
                    AlertDialog.Builder(this@MainActivity)
                        .setMessage("更新包校验失败（哈希或签名不符），已丢弃。")
                        .setPositiveButton("确定", null)
                        .show()
                }
                return
            }
            pendingInstallUri = androidx.core.content.FileProvider.getUriForFile(
                this@MainActivity, "$packageName.fileprovider", priv)
            tryInstall()
        }
    }

    private fun sha256Of(uri: Uri): String {
        val md = MessageDigest.getInstance("SHA-256")
        contentResolver.openInputStream(uri)!!.use { s ->
            val buf = ByteArray(8192)
            while (true) {
                val n = s.read(buf)
                if (n < 0) break
                md.update(buf, 0, n)
            }
        }
        return md.digest().joinToString("") { "%02x".format(it) }
    }

    private fun tryInstall() {
        val uri = pendingInstallUri ?: return
        if (Build.VERSION.SDK_INT >= 26 && !packageManager.canRequestPackageInstalls()) {
            AlertDialog.Builder(this)
                .setMessage("请允许 my4d 安装未知应用，然后返回继续更新")
                .setPositiveButton("去设置") { _, _ ->
                    try {
                        startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                            Uri.parse("package:$packageName")))
                    } catch (_: ActivityNotFoundException) {
                    }
                }
                .setNegativeButton("取消") { _, _ -> pendingInstallUri = null }
                .show()
            return
        }
        pendingInstallUri = null
        try {
            startActivity(Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, "application/vnd.android.package-archive")
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
            })
        } catch (_: ActivityNotFoundException) {
        }
    }

    override fun onResume() {
        super.onResume()
        tryRestoreInstall()
        if (pendingInstallUri != null) tryInstall()
    }

    override fun onBackPressed() {
        if (webView.canGoBack()) webView.goBack() else super.onBackPressed()
    }

    private fun tryRestoreInstall() {
        val dm = getSystemService(DownloadManager::class.java) ?: return
        val cursor = dm.query(DownloadManager.Query().setFilterByStatus(DownloadManager.STATUS_SUCCESSFUL)) ?: return
        val idCol = cursor.getColumnIndex(DownloadManager.COLUMN_ID)
        if (idCol < 0) {
            cursor.close()
            return
        }
        val curCode = try {
            packageManager.getPackageInfo(packageName, 0).longVersionCode
        } catch (_: Exception) {
            -1L
        }
        cursor.use { c ->
            while (c.moveToNext()) {
                val id = c.getLong(idCol)
                val uri = dm.getUriForDownloadedFile(id) ?: continue
                val input = contentResolver.openInputStream(uri) ?: continue
                val dir = File(cacheDir, "updates")
                if (!dir.exists()) dir.mkdirs()
                val priv = File(dir, "my4d-update.apk")
                try {
                    input.use { i -> FileOutputStream(priv).use { o -> i.copyTo(o) } }
                } catch (_: Exception) {
                    continue
                }
                val info = packageManager.getPackageArchiveInfo(priv.absolutePath, 0)
                val newCode = info?.longVersionCode ?: -1L
                if (newCode <= curCode) {
                    dm.remove(id)
                    continue
                }
                if (!signedByUs(priv)) {
                    dm.remove(id)
                    continue
                }
                val installUri = FileProvider.getUriForFile(this, "$packageName.fileprovider", priv)
                launchInstall(installUri)
                dm.remove(id)
                return
            }
        }
    }

    private fun launchInstall(uri: Uri) {
        val type = "application/vnd.android.package-archive"
        val flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK
        try {
            startActivity(Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, type)
                addFlags(flags)
            })
            return
        } catch (_: Exception) {
        }
        try {
            startActivity(Intent(Intent.ACTION_INSTALL_PACKAGE).apply {
                setDataAndType(uri, type)
                addFlags(flags)
            })
        } catch (_: Exception) {
        }
    }

    override fun onDestroy() {
    if (Build.VERSION.SDK_INT >= 33) {
        (backCallback as? OnBackInvokedCallback)?.let {
            onBackInvokedDispatcher.unregisterOnBackInvokedCallback(it)
        }
        backCallback = null
    }
        if (receiverRegistered) {
            try {
                unregisterReceiver(downloadDone)
            } catch (_: IllegalArgumentException) {
            }
            receiverRegistered = false
        }
        if (::webView.isInitialized) {
            (webView.parent as? ViewGroup)?.removeView(webView)
            webView.destroy()
        }
        super.onDestroy()
    }
}
