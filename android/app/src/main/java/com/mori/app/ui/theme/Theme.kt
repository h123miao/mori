package com.mori.app.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val MoriColorScheme = lightColorScheme(
    primary = DeepGreen,
    onPrimary = Cream,
    primaryContainer = PaleGreen,
    onPrimaryContainer = Ink,
    secondary = LeafGreen,
    onSecondary = Cream,
    background = Cream,
    onBackground = Ink,
    surface = CreamCard,
    onSurface = Ink,
    surfaceVariant = PaleGreen,
    onSurfaceVariant = MutedInk,
    outline = LineColor,
    error = Color(0xFFB3261E)
)

@Composable
fun MoriTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = MoriColorScheme,
        typography = MoriTypography,
        content = content
    )
}
