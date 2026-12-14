<img src="../../src/hi/static/img/hi-logo-w-tagline-197x96.png" alt="Home Information Logo" width="128">

# <img src="../../src/hi/static/img/integrations/immich.png" alt="Immich Logo" width="36"> Immich

## Overview

This integration lets **Home Information (HI)** search an **Immich**
self-hosted photo and video library and attach individual assets from it as
references on existing HI items and Locations. Immich does not import any
items into HI — it contributes references that get saved as links on items
you already have.  Typical use cases: link an appliance's serial-plate
photo to its HI item, attach a room photo to a Location, or save a
before/after maintenance shot to the relevant HI item or location.

## Prerequisites

- A reachable Immich server. The HI server must be able to reach
  Immich over HTTP or HTTPS at the URL you will configure;
  cross-origin browser fetches are not used, so reverse proxies are
  fine as long as the HI server can reach the address.
- An Immich user account, signed in to the Immich web UI.
- The ability to create API keys for that account.

## Obtaining credentials

1. Sign in to Immich as the user whose photos you want to expose
   through HI. Search through the API key covers only that user's
   own library (plus any partner libraries that user has chosen to
   show in their timeline). For a shared household HI install, use
   the shared household Immich account that holds the photos. An
   Immich admin account is usually the wrong choice: admins
   manage users but cannot see other users' libraries, so searches
   return nothing.
2. Click your profile picture (top-right) and choose **Account
   Settings**.
3. Open the **API Keys** section and click **New API Key**.
4. Grant at least the **`asset.read`** permission. No other scopes
   are required for this integration. Name the key something you
   will recognize later (e.g. "Home Information") and copy the
   generated key.

## Configuration values

| Field | What to enter | Notes |
|-------|---------------|-------|
| API URL | Base URL of your Immich server, e.g. `https://immich.example.com/` | Either form works (trailing slash optional). Use the same scheme + host you use in the browser. The integration appends `/api/...` paths internally. |
| API Key | The key copied from Immich's Account Settings → API Keys | Sent as the `x-api-key` header on every upstream call. Treated as a secret. |

## Setup walkthrough

Immich is configured from the **Content Sources** tab on the
Configure page (it is not on the Connectors tab — see
[Integrations](../Integrations.md) for the distinction).

1. In HI, click **CONFIGURE** at the bottom of the screen.
2. Select the **Content Sources** tab.
3. Choose **Immich** and fill in the two configuration values above.
   **Test Connection** issues a small probe against your Immich
   server and reports back; **Save** records the values.

Once Immich is configured, use it from any item or Location edit
page:

1. Click **Link Content** in the action bar to open the picker.
2. Type a query (e.g. "kitchen faucet", "serial plate", "summer
   sunset"), tick the assets you want, and click **Add Links** (the
   button shows the running count, e.g. "Add 3 Links").

Each selection becomes a card on the item showing the asset's
thumbnail and filename. Tap the thumbnail of a photo or video to view
it in HI's file viewer — this works on every device, including console
kiosks without browser navigation. For photos, HI shows Immich's
preview rendition so HEIC and other camera formats display too; for
videos, HI streams Immich's playback rendition and passes HTTP byte
ranges through so you can seek. The Immich logo button below the
thumbnail opens the asset on your Immich server instead (you
authenticate with Immich's own session).

For reliable video playback across browsers and console kiosks, check
Immich's **Video Transcoding Settings** (under Immich Administration →
Settings): Immich's playback endpoint serves the transcoded MP4 when a
transcoded copy exists, or falls back to the original file otherwise.
Setting Immich's **Transcode Policy** to transcode videos that are not
already browser-compatible (or `All videos` with H.264/MP4 output)
ensures camera formats like `.mov` / HEVC play smoothly in HI's
viewer.

Search is powered by Immich's **Smart Search** (CLIP semantic
search), the same engine that drives Immich's own web UI search bar.
Natural-language queries work — you do not need to remember filenames.

## Troubleshooting

### Test Connection fails with "Immich API key not recognized"

The key was rejected (HTTP 401). Verify the key in Immich's Account
Settings → API Keys and re-paste it. Keys are sensitive to
leading/trailing whitespace. If the key was deleted in Immich, create
a new one and update the field.

### Test Connection fails with "missing the `asset.read` permission"

The key is valid but lacks the required scope (HTTP 403). Open the
key in Immich's Account Settings → API Keys and confirm `asset.read`
is granted; recreate the key if the scope cannot be added after the
fact.

### Test Connection fails with "Immich unreachable"

The HI server cannot reach the configured URL. Check the scheme
(`http` vs. `https`), hostname, and port; from a shell on the HI
server, try `curl -I <API URL>` to confirm reachability.

### Picker returns no results

Confirm the query against Immich's own web search bar as the same
user whose key you configured. If Immich's search returns nothing
for the same query, the key's user lacks visibility into the assets
you expect — try the same query while signed into Immich as that
user. If the key was created under an admin account rather than the
account that owns the photos, this is the likely cause: recreate the
key under the photo-owning account (see
[Obtaining credentials](#obtaining-credentials)). When comparing,
make sure Immich's search bar is in Smart (context) mode; filename
or description matches in the web UI do not reflect what HI's Smart
Search sees. Smart search is semantic, so try simpler or more concrete
terms ("blue car", "kitchen sink") rather than long descriptions.

### Picker shows a red error banner

The integration could not complete the search (auth rejected, server
unreachable, or unexpected upstream response). The banner names the
specific failure mode; use the corresponding entry above to resolve
it. The picker stays usable — you can retry after fixing the
configuration.

### Thumbnails do not load in the picker

Thumbnails are fetched through HI so the browser does not need an
Immich session. If thumbnails appear broken, check the HI logs for
`Immich thumb proxy` warnings — the upstream URL or key is likely
misconfigured. The picker still works without thumbnails; the
fallback icon is used.

### A photo or video shows "Couldn't load this file" in HI's viewer

HI fetches photos and videos from Immich with the configured API key.
Check the HI logs for `External reference content` warnings — Immich
is likely unreachable or the key was revoked. For videos, this can also
mean Immich served an untranscoded container (such as `video/quicktime`
for an iPhone `.mov`) that browsers cannot play directly; check Immich's
video transcoding policy and re-transcode the asset if needed. If the
asset was deleted in Immich, unlink it from the item.

### Saved links open Immich's login page

The Immich logo button points to
Immich's per-asset URL; it takes you to Immich directly, not through
HI. You authenticate with
Immich's own session. If you are not signed in to Immich when you
click, Immich will prompt you.

## Known limitations

- Search uses Immich's Smart Search exclusively. Filename-only or
  strictly-structured metadata search is not exposed; Immich's own
  `/api/search/metadata` endpoint has no free-text query field, so
  there is no second mode that would meaningfully behave differently
  for typed queries.
- Video playback relies on Immich's `/video/playback` rendition being
  a browser-playable format (MP4, WebM, or Ogg). If Immich skips
  transcoding an incompatible container such as `.mov` (QuickTime),
  the video will not play in HI's viewer and must be transcoded in
  Immich or opened directly in Immich via the logo button.
- Streaming large videos through HI holds an app-server worker while
  chunks or byte ranges are being transferred. This is normal for
  on-demand playback, though many simultaneous video viewers or heavy
  scrubbing will occupy more server workers than still-image previews.
- No album browsing or album-scoped search. The picker queries
  Immich's whole searchable corpus for the configured key.
- A single thumbnail size is used. The picker's responsive layout
  scales it to fit; thumbnails do not adapt per-result.
- Saved attribute links point to your Immich server's URL. If you
  later reconfigure Immich at a different host, those saved links
  will not automatically follow.
- There is no continuous sync. The integration only fetches when an
  operator opens the picker and searches. No background polling, no
  monitor health UI.
- The integration does not create HI items of its own. Assets are
  only attachable to items / Locations that already exist in HI.
