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
            text = "步数权限\n\n双栖 MORI 读取当天的汇总步数和来源。点击同步后，步数会保存到当前业务账号，用于健康报告。你可以在 Health Connect 随时撤回读取权限。"
        })
    }
}
