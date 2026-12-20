package com.mori.app

import android.app.Activity
import android.os.Bundle
import android.widget.TextView

class HealthPermissionsActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(TextView(this).apply {
            textSize = 17f
            setPadding(48, 72, 48, 48)
            text = "健康数据权限\n\nMORI 仅在你点击同步后，读取小米运动健康写入的步数、距离、运动、活动热量、睡眠、心率、静息心率和血氧。已授权的数据和来源会保存到当前业务账号，用于健康报告。你可以在 Health Connect 随时撤回读取权限。"
        })
    }
}
