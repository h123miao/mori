package com.mori.preview;
import android.app.Activity;
import android.webkit.*;
import android.os.Bundle;
public class Preview extends Activity {
    WebView web;
    @Override public void onCreate(Bundle b){
        super.onCreate(b);
        getWindow().setStatusBarColor(0xfffaf8ee);
        getWindow().setNavigationBarColor(0xfffaf8ee);
        getWindow().getDecorView().setSystemUiVisibility(8208);
        web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        web.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView w, WebResourceRequest r){return true;}
        });
        web.setBackgroundColor(0xfffaf8ee);
        setContentView(web);
        web.loadUrl("file:///android_asset/index.html");
    }
    @Override public void onBackPressed(){ web.evaluateJavascript("navigateBack()",v->{if(!"true".equals(v))finish();}); }
}
