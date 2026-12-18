import QtQuick

// Native glyphs at a half-device-pixel origin can lose or repeat an atlas
// column on fractional displays. Bias ties by one 26.6 unit after layout.
// Leave the font metrics, line breaking and input coordinates intact.
Translate {
    x: Screen.devicePixelRatio % 1 ? 1 / (64 * Screen.devicePixelRatio) : 0
}
