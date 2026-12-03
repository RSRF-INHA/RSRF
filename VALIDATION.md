# Validation

- Existing 15 files from the seasonal-comparison reference ZIP were copied byte-for-byte into `rsrf/`. The comparison CSV, JSON and log in `docs/downloads/` also match the original byte-for-byte. No model was retrained or experiment changed.
- JavaScript syntax checked with Node.js. All relative local HTML links and asset/download paths resolve inside `docs/`.
- Chromium rendered the four pages with their original CSS/JavaScript inlined in the test harness. Checked native MathML, the anchor sliders and reset, probability slider, and all 105 metric/period combinations. No JavaScript page errors were observed. No document-level horizontal overflow at viewport widths 360 and 390 pixels.
- GitHub link generation checked using a simulated standard GitHub Pages URL and an explicit repository configuration; the local preview does not invent a repository URL. These are logic tests, not a published website.
- Direct browser navigation to GitHub Pages was blocked by this execution environment, so real link navigation, download and live deployment have not been tested. The e-means public page content was inspected for its article-oriented structure; its CSS was not copied.
- Added `rsrf/requirements.txt` for reproduction; core package pins follow the existing experiment metadata. Installation in a clean Python 3.12 environment was not tested in this revision.
