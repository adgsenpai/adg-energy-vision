# How it works

## Reading the number (`server/vision.py`)

1. **Find the meter.** SIFT features in the new photo are matched to a reference photo of the same meter, and RANSAC finds the
   homography between them. The digit cells are then always in the same place, even if the camera was bumped or moved.
2. **Flatten the light.** A morphological closing removes the strokes and leaves the backlight. Subtracting the photo from it leaves only ink.
3. **Read each cell twice.** First by correlation with ten drawn seven-segment digits. Then by checking which on/off pattern best splits
   the seven segment brightnesses. If the two disagree, confidence drops and the reading is rejected.
4. **Require the decimal point.** Without it, the meter is showing something other than the balance.

Also tried on 16 real photos: CLAHE (local contrast), Wiener deblurring with a disc-shaped blur at 12 settings, and averaging photos. All of them, and the
method above, read all digits correctly, and none was clearly more certain, so the simple method stayed. Lens blur removes detail that software cannot bring back.

## Trusting the number (`server/tracker.py`)

A small fall is accepted at once if it is possible at the maximum power (15 kW by default). Anything else (a rise, a big fall, the first reading)
must be seen in three photos in a row. A rise of at least 1 kWh is a top-up. A big fall is reported with "cause not known".

A reading the server is not sure about is refused, and up to three new photos follow 5 seconds apart. A looser confidence formula was tried instead
and dropped: on synthetic damaged digits it accepted 13% more correct readings, but almost twice as many wrong ones.

When the meter cannot be seen, for example while someone loads electricity, that is logged quietly. A reminder follows after 45 minutes.

## Usage and demand (`server/stats.py`, `server/model.py`)

The meter moves in 0.1 kWh steps. Demand is the derivative of the balance:

    power (kW) = -Δbalance (kWh) / Δtime (h)

Each step is spread evenly over the time since the last one, then added up per hour. Hours filled in across a silence of over 2 hours are marked as estimates.

**High use.** The normal value for an hour is the median of that hour and its two neighbours on earlier days (the overall median until there is enough data;
nothing at all before 6 full hours). A CUSUM adds up `log(demand / normal) - 0.35` for every minute and alerts at 6. About 2 times normal
takes roughly 17 minutes, 4 times normal about 6. A kettle does not trigger it.

**Forecast.** Ridge regression on the time of day (three harmonics), weekend, the same hour yesterday and the usual use for that hour. It needs 72 full hours.
The newest quarter of the data is held out. If the model does not beat the plain hourly average there, the average is used instead, and the dashboard shows which one and its error.

## Reports (`server/report.py`)

At 07:00 (you can change this) the server emails a report for the day before; on Mondays also for the week and on the first also for the month. Each has a PDF
with charts, top-ups and alerts. Every person gets each report once, also when sending has to be retried. If readings cover only part of the period, the report says so.
The same PDFs can be downloaded from the dashboard.

## Not built yet

A second opinion from a vision language model, and training on photos of other meters.
