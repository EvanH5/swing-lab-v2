// Swing Lab itself, from the Mac, inside the app (user, 2026-11-26). Since 2026-12-21 the app works by itself
// and this is an extra page, opened with the laptop button; the bar at the top goes back. It is the
// website's phone access: https://<Mac>.local:8767/ with Settings › Phone access on in Swing Lab.
// The first time, the page asks for the 6-digit pairing code (Lab › Record on the Mac) and the
// iPhone must trust Swing Lab's local certificate; after that every page, setting, Lab tool and the
// video recording are the website's own. If the Mac can't be reached, the page closes
// and the app says why (onUnreachable). Once the page is paired (its 6-digit code), the app reads the page's token
// (localStorage 'swinglab_phone_token', web/static/phone.js) and uses it to send the phone's swings (onToken).
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:webview_flutter/webview_flutter.dart';
import 'package:webview_flutter_android/webview_flutter_android.dart';
import 'package:webview_flutter_wkwebview/webview_flutter_wkwebview.dart';

import '../ui/tokens.dart';

class MacSwingLab extends StatefulWidget {
  final String url;
  final void Function(String why) onUnreachable;
  final void Function(String token)? onToken;
  const MacSwingLab({super.key, required this.url, required this.onUnreachable, this.onToken});
  @override
  State<MacSwingLab> createState() => _MacSwingLabState();
}

class _MacSwingLabState extends State<MacSwingLab> {
  late final WebViewController web;
  bool loaded = false;
  static const _perm = MethodChannel('swinglab/permissions');   // Android: camera + microphone at runtime

  @override
  void initState() {
    super.initState();
    final PlatformWebViewControllerCreationParams params = WebViewPlatform.instance is WebKitWebViewPlatform
        // inline video and the camera page's live preview play without going full screen
        ? WebKitWebViewControllerCreationParams(allowsInlineMediaPlayback: true, mediaTypesRequiringUserAction: const {})
        : const PlatformWebViewControllerCreationParams();
    web = WebViewController.fromPlatformCreationParams(params, onPermissionRequest: (r) async {
      // the Record page's camera and the phone camera page ask for the camera (and microphone)
      if (Platform.isAndroid) {
        try {
          await _perm.invokeMethod('cameraAndMic');
        } catch (_) {}
      }
      await r.grant();
    })
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setBackgroundColor(SL.light.brand)
      ..setNavigationDelegate(NavigationDelegate(
        onPageFinished: (_) {
          if (mounted) setState(() => loaded = true);
          _readToken();
        },
        onWebResourceError: (e) {
          if (e.isForMainFrame ?? true) widget.onUnreachable(e.description);
        },
      ));
    _load();
    if (web.platform is AndroidWebViewController) {
      (web.platform as AndroidWebViewController).setMediaPlaybackRequiresUserGesture(false);
    }
  }

  Future<void> _load() => web.loadRequest(Uri.parse(widget.url));

  /// The page's pairing token, if it has one (iOS returns the string, Android its JSON form).
  Future<void> _readToken() async {
    if (widget.onToken == null) return;
    try {
      var v = '${await web.runJavaScriptReturningResult("localStorage.getItem('swinglab_phone_token') || ''")}';
      if (v.length >= 2 && v.startsWith('"') && v.endsWith('"')) v = v.substring(1, v.length - 1);
      if (v.isNotEmpty && v != 'null') widget.onToken!(v);
    } catch (_) {
      // not the Mac's page (or no storage): nothing to take
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = SL.of(context);
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: SystemUiOverlayStyle.light,
      child: Scaffold(
        backgroundColor: t.brand,               // behind the status bar: the website's green top bar continues
        body: SafeArea(
          bottom: false,                        // the website pads its own tab bar (safe-area insets)
          child: Column(children: [
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                onPressed: () => Navigator.of(context).maybePop(),
                icon: Icon(Icons.chevron_left, color: t.onBrand),
                label: Text('Back to the app', style: t.text(15, color: t.onBrand, weight: FontWeight.w600)),
              ),
            ),
            Expanded(child: Stack(children: [
            WebViewWidget(controller: web),
            if (!loaded)
              Container(
                color: t.bg,
                alignment: Alignment.center,
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                  const CircularProgressIndicator.adaptive(),
                  const SizedBox(height: 14),
                  Text('Opening Swing Lab on your Mac…', style: t.quiet(15)),
                ]),
              ),
            ])),
          ]),
        ),
      ),
    );
  }
}
