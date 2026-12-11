package com.mori.app.data

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

/**
 * 应用级容器：持有当前 Repository（Demo 或 Api）、会话存储、持久化状态。
 *
 * 第二轮修复：
 * - dataSource 与 revision 是 Compose 状态，切源后界面一定会拿到新实例，不会残留旧源的数据。
 * - ApiRepository 从 store 恢复 token，重启后无需重新登录（失效时由 401 触发重新认证）。
 * - 清理边界见 SessionStore 的注释；这里只做编排。
 */
class AppContainer(context: Context) {
    val store = SessionStore(context)
    private var demoRepo: DemoRepository? = null
    private var apiRepo: ApiRepository? = null

    var dataSource: DataSource by mutableStateOf(store.dataSource)
        private set

    /** 每次切源/重置 +1，供 Compose 触发重建 */
    var revision: Int by mutableIntStateOf(0)
        private set

    fun repository(): MoriRepository = when (dataSource) {
        DataSource.DEMO -> demoRepo ?: DemoRepository(store).also { demoRepo = it }
        DataSource.API -> apiRepo ?: ApiRepository(
            baseUrl = store.apiBaseUrl,
            token = store.apiToken
        ).also { apiRepo = it }
    }

    fun apiRepository(): ApiRepository? = apiRepo

    /** 当前数据源对应的账号标识；API 未建会话时返回空串，绝不回退到 demo 用户 */
    fun accountId(): String = store.activeUserId(dataSource)

    fun isOnboarded(): Boolean = store.isOnboarded(dataSource)

    /**
     * 切换数据源。
     * 清理范围：旧实例的内存缓存 + 目标源的认证态（API 必须重新建会话）。
     * 保留范围：Demo 的会话与任务（属于本地进度）、服务地址配置。
     */
    suspend fun switchDataSource(next: DataSource) {
        if (next == dataSource) return
        repository().clearSessionCache()
        if (next == DataSource.API) store.clearApiAuth()
        dataSource = next
        store.dataSource = next
        // 丢掉两个实现，下一次 repository() 会按新源重新构建
        demoRepo = null
        apiRepo = null
        revision++
    }

    suspend fun setApiBaseUrl(url: String) {
        val next = url.trim().trimEnd('/')
        if (next == store.apiBaseUrl.trimEnd('/')) return
        signOutApi()
        store.apiBaseUrl = next
    }

    /** 退出认证（401 / 手动）：只清 API 命名空间与该实例缓存 */
    suspend fun signOutApi() {
        apiRepo?.clearSessionCache()
        store.clearApiAuth()
        apiRepo = null
        revision++
    }

    /** 重置演示进度（问卷 / 会话 / 任务），用于复现首次体验 */
    fun resetDemo() {
        store.clearDemoProgress()
        demoRepo = null
        revision++
    }

    /** 持久化 API 账号信息（token 只在服务端返回后写入） */
    fun saveApiAccount(account: Account) {
        store.apiUserId = account.userId
        store.apiToken = account.token
        store.apiDisplayName = account.displayName
        store.displayName = account.displayName
        store.apiOnboardingComplete = account.onboardingComplete
    }
}
