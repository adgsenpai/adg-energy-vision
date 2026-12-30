# Calibration

The server needs one good photo of your meter and the position of each digit. Do this once. Small camera moves later are handled automatically.

1. Save a sharp photo that shows the display and some fixed detail around it (text, buttons) as `data/calibration/reference.jpg`.
2. Open it in an image editor and note pixel positions. A digit cell is the box that a full `8` would fill; a `1` only fills its right side.
3. Write `data/calibration/calibration.json`, with cells from left to right. Include the empty cells on the left for bigger balances.

```json
{"cells": [[603, 991, 703, 1241], [755, 991, 855, 1241], [903, 991, 1003, 1241], [1054, 991, 1154, 1241]],
 "decimals": 1, "dot": [1027, 1236]}
```

`cells` are `[left, top, right, bottom]` and `dot` is the centre of the decimal point.

The photo stays in `data/`, which git ignores. Meter photos can show your meter number, so do not publish them.
