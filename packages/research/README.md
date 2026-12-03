# omie-research

The asset catalogue and research-view composition layer — Phase 5.

**Contains no research logic and no engines.** It answers two questions for
the UI:

- `list_assets()` — which assets can be looked up?
- `build_asset_view(symbol)` — give me this asset's research page.

It exists because the UI must not decide which engines apply to which asset
(that would be logic in the rendering layer), and because that decision needs
to see both `omie-core` and `omie-gold` at once — so it cannot live in either
of them without inverting the dependency direction.

When an EGX engine arrives in Phase 4b, it registers here. Nothing about the
UI changes.
