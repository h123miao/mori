package com.mori.app.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.animation.*
import androidx.compose.animation.core.*
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.*
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import com.mori.app.R
import com.mori.app.data.*
import com.mori.app.data.Companion as Buddy
import com.mori.app.ui.theme.*
import kotlinx.coroutines.delay


import android.graphics.BitmapFactory
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.launch
import java.io.File

internal val LocalJournalAccount=staticCompositionLocalOf<String>{error("Missing notebook owner")}

@Composable
internal fun JournalPictures(entryId:String){
    val context=LocalContext.current
    val account=LocalJournalAccount.current
    val dir=remember(account,entryId){
        val id=java.util.UUID.nameUUIDFromBytes("$account/$entryId".toByteArray())
        File(context.noBackupFilesDir,"journal/$id")
    }
    var files by remember(dir){mutableStateOf(dir.listFiles().orEmpty().filter{it.extension=="img"}.sorted())}
    var preview by remember(dir){mutableStateOf<File?>(null)}
    var error by remember {mutableStateOf("")}
    val scope=rememberCoroutineScope()
    var saving by remember {mutableStateOf(false)}
    fun addImage(read:()->android.graphics.Bitmap?) {
        if(files.size>=3 || saving)return
        saving=true
        scope.launch {
            val photo=withContext(Dispatchers.IO){
                dir.mkdirs()
                val file=File(dir,java.util.UUID.randomUUID().toString()+".img")
                runCatching {
                    val image=requireNotNull(read())
                    file.outputStream().use { check(image.compress(android.graphics.Bitmap.CompressFormat.JPEG,88,it)) }
                    file
                }.onFailure{file.delete()}.getOrNull()
            }
            saving=false
            if(photo!=null){files=files+photo;error=""}else error="无法保存，请重新选择有效照片"
        }
    }
    val choose=rememberLauncherForActivityResult(ActivityResultContracts.GetContent()){uri->
        if(uri?.scheme=="content")addImage {loadScaledBitmap(context,uri)}
    }
    val camera=rememberLauncherForActivityResult(ActivityResultContracts.TakePicturePreview()){image->
        if(image!=null)addImage {image}
    }
    if(files.size<3)TextButton(enabled=!saving,onClick={runCatching{camera.launch(null)}.onFailure{error="相机不可用"}}){Text("拍照添加")}
    Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
        files.forEach { file ->
            Photo(file,Modifier.size(64.dp).clip(RoundedCornerShape(8.dp)).clickable{preview=file})
        }
        if(files.size<3)TextButton(onClick={choose.launch("image/*")}){Text("＋ 本机照片")}
    }
    if(error.isNotEmpty())Text(error)
    preview?.let { photo ->
        AlertDialog(onDismissRequest={preview=null},text={Photo(photo,Modifier.fillMaxWidth().height(360.dp))},
            confirmButton={TextButton(onClick={preview=null}){Text("关闭")}},
            dismissButton={TextButton(onClick={if(photo.delete())files=files-photo;preview=null}){Text("移除照片")}})
    }
}

@Composable
private fun Photo(file:File,modifier:Modifier){
    val bitmap by produceState<ImageBitmap?>(null,file){
        value=withContext(Dispatchers.IO){
            runCatching{
                val opts=BitmapFactory.Options().apply{inJustDecodeBounds=true}
                BitmapFactory.decodeFile(file.path,opts)
                opts.inJustDecodeBounds=false
                opts.inSampleSize=1
                while(maxOf(opts.outWidth,opts.outHeight)/opts.inSampleSize>1280)opts.inSampleSize*=2
                BitmapFactory.decodeFile(file.path,opts)?.asImageBitmap()
            }.getOrNull()
        }
    }
    bitmap?.let { Image(it,"手账照片",modifier,contentScale=ContentScale.Fit) }
}
