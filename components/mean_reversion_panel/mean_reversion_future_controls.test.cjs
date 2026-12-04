const assert = require("node:assert/strict");
const test = require("node:test");
const helpers = require("./panel.js");

test("day-resolution horizon maps endpoints, leap dates and intermediate days", () => {
  const anchor = "2024-02-29";
  const maximum = helpers.addCalendarYears(anchor, 20);
  assert.equal(maximum, "2044-02-29");
  const days = helpers.dayDistance(anchor, maximum);
  assert.equal(helpers.sliderDayForDate(anchor, maximum, anchor), 0);
  assert.equal(helpers.sliderDayForDate(anchor, maximum, maximum), days);
  assert.equal(helpers.addDays(anchor, 1), "2024-03-01");
  assert.equal(helpers.addDays(anchor, 17), "2024-03-17");
  assert.equal(helpers.dayDistance(anchor, "2024-03-17"), 17);
  assert.equal(helpers.formatHorizonDays(1), "1 day");
  assert.equal(helpers.formatHorizonDays(2), "2 days");
  assert.equal(helpers.formatHorizonDays(days), "20.0 years");
  assert.equal(helpers.horizonDayLimit(anchor, "2050-02-28"), days,
    "the day-resolution slider never exceeds 20 calendar years");
});

test("calendar-year presets clamp leap day correctly", () => {
  assert.equal(helpers.addCalendarYears("2024-02-29", 1), "2025-02-28");
  assert.equal(helpers.addCalendarYears("2024-02-29", 4), "2028-02-29");
});

test("visible positive log data determines fit; hidden, floor and out-of-window traces do not", () => {
  const fitted = helpers.fitVisibleLogRange([
    {name: "Upper trend", x: ["2025-01-01", "2025-02-01"], y: [10, 100]},
    {name: "Mean trend", x: ["2025-01-01"], y: [20], visible: "legendonly"},
    {name: "Buy-zone plot floor", x: ["2025-01-01"], y: [0.001]},
    {name: "Below buy zone", x: ["2025-01-01"], y: [5]},
    {name: "Actual", x: ["2026-01-01"], y: [100000]},
    {name: "Lower trend", x: ["2025-01-01"], y: [-2]}
  ], "2025-01-01", "2025-03-01");
  assert.ok(fitted);
  assert.ok(fitted.range[0] < 1);
  assert.ok(fitted.range[1] > 2);
  assert.ok(fitted.range[1] < 3);
});

test("invalid dates and reversed ranges are rejected", () => {
  assert.equal(helpers.parseIsoDay("2025-02-29"), null);
  assert.equal(helpers.parseIsoDay("2024-02-29"), "2024-02-29");
  assert.equal(helpers.dayDistance("2025-02-30", "2025-03-01"), null);
  assert.equal(helpers.sliderDayForDate("2025-01-01", "2025-01-02", "not-a-date"), null);
  assert.equal(helpers.fitVisibleLogRange([{y:[1]}], "2025-03-02", "2025-03-01"), null);
  assert.equal(helpers.isValidProjectionDate("2025-01-01", "2025-01-02"), false);
  assert.equal(helpers.isValidProjectionDate("2025-01-02", "2025-01-02"), true);
  assert.equal(helpers.isValidProjectionDate("bad", "2025-01-02"), false);
});

test("unavailable or short prepared data does not advertise a 20-year slider", () => {
  const contract = {anchor_date:"2025-01-01", maximum_date:"2045-01-01"};
  assert.deepEqual(helpers.futureDataAvailability({future_controls:contract}), {
    hasAnyData:false, hasPreparedFuture:false
  });
  const figure = {data:[{x:["2025-01-01", "2028-01-01"], y:[1, 2]}]};
  const short = helpers.futureDataAvailability({...contract, figure, future_controls:contract});
  assert.equal(short.hasAnyData, true);
  assert.equal(short.hasPreparedFuture, false);
  const prepared = helpers.futureDataAvailability({
    figure,
    future_figure:{data:[{x:["2025-01-01", "2045-01-01"], y:[1, 2]}]},
    future_controls:contract
  });
  assert.equal(prepared.hasPreparedFuture, true);
});

test("native auto-range figures preserve full history and future lower-zone boundary", () => {
  const base = {data: [
    {name: "SOXL · actual", x: ["2024-12-01", "2025-01-01"], y: [10, 12]},
    {name: "Upper trend", x: ["2025-01-01"], y: [20], customdata: [["2025-01-01", 20, 0.5]]},
    {name: "Below buy zone", x: ["2025-01-01"], y: [6], fill: "tonexty"}
  ], layout: {xaxis:{autorange:true}, yaxis:{type:"log"}}};
  const future = {data: [
    {name: "SOXL · actual", x: ["2024-12-01", "2025-01-01"], y: [10, 12]},
    {name: "Upper trend", x: ["2025-01-01", "2045-01-01"], y: [20, 30],
      customdata: [["2025-01-01", 20, 0.5], ["2045-01-01", 30, 0.6]]},
    {name: "Below buy zone", x: ["2025-01-01", "2045-01-01"], y: [6, 3], fill: "tonexty"},
    {name: "Buy-zone plot floor", x: ["2025-01-01", "2045-01-01"], y: [0.001, 0.001]}
  ], layout: {}};
  const composed = helpers.composeFutureFigure(base, future, "2025-03-01", {});
  assert.equal(composed.data[0].y.length, 2);
  assert.equal(composed.data.find(t => t.name === "Upper trend").y.length, 2);
  assert.equal(composed.layout.xaxis.type, "date");
  assert.equal(composed.layout.xaxis.autorange, false);
  assert.deepEqual(composed.layout.xaxis.range, ["2024-12-01", "2025-03-01"]);
  const below = composed.data.find(t => t.name === "Below buy zone");
  assert.deepEqual(below.x, ["2025-01-01", "2045-01-01"]);
  assert.deepEqual(below.y, [6, 3], "the shaded lower boundary must retain prepared values");
  const floor = composed.data.find(t => t.name === "Buy-zone plot floor");
  assert.equal(floor.y.length, 2);
  assert.equal(floor.y[0], floor.y[1], "only the synthetic plot floor follows the fitted floor");
  assert.equal(base.data[0].y.length, 2);
  assert.equal(base.data[2].y.length, 1);
  assert.equal(future.data[1].y.length, 2);
});

test("day-by-day endpoint changes keep native range, labels and visible log fit coherent", () => {
  const base = {
    data: [
      {name:"Actual", x:["2025-01-01", "2025-01-02"], y:[10, 12]},
      {name:"Upper trend", x:["2025-01-02"], y:[20], customdata:[["2025-01-02", 20, .5]]}
    ],
    layout:{xaxis:{autorange:true}, yaxis:{type:"log", range:[-3, 6]}}
  };
  const future = {
    data:[
      {name:"Actual", x:["2025-01-01", "2025-01-02"], y:[10, 12]},
      {name:"Upper trend", x:["2025-01-02", "2025-01-03", "2045-01-02"],
        y:[20, 25, 100], customdata:[
          ["2025-01-02", 20, .5], ["2025-01-03", 25, .6], ["2045-01-02", 100, .7]
        ]}
    ],
    layout:{}
  };
  const anchor = "2025-01-02";
  const selected = helpers.addDays(anchor, 1);
  const figure = helpers.composeFutureFigure(base, future, selected, {});
  assert.equal(helpers.formatHorizonDays(helpers.dayDistance(anchor, selected)), "1 day");
  assert.deepEqual(figure.layout.xaxis.range, ["2025-01-01", selected]);
  assert.equal(figure.layout.xaxis.autorange, false);
  assert.ok(figure.layout.yaxis.range[1] < 2, "values past selected day do not affect the fit");
  assert.equal(figure.data.find(t => t.name === "Upper trend").x.at(-1), "2045-01-02");
  assert.deepEqual(helpers.resolveDateRange(base.data, {autorange:true}, "2125-01-02"),
    ["2025-01-01", "2125-01-02"], "custom-date fallback retains earliest historical x");
});

test("price labels are regenerated for a changed logarithmic range", () => {
  const old = {type:"log", tickmode:"array", tickvals:[1, 2], ticktext:["old", "old"]};
  const axis = helpers.fittedPriceAxis(old, {range:[-2, 5]});
  assert.equal(axis.tickvals.length, 6);
  assert.equal(axis.ticktext.length, 6);
  assert.equal(axis.tickvals[0], .01);
  assert.equal(axis.tickvals.at(-1), 100000);
  assert.equal(axis.ticktext.at(-1), "$100,000");
  assert.deepEqual(old.ticktext, ["old", "old"], "fitting never mutates the server figure");
});

test("panel commits stay inside the prepared range without constraining the main date picker", () => {
  assert.equal(helpers.isValidProjectionDate("2026-12-04", "2026-12-04", "2046-12-04"), true);
  assert.equal(helpers.isValidProjectionDate("2046-12-04", "2026-12-04", "2046-12-04"), true);
  assert.equal(helpers.isValidProjectionDate("2046-12-05", "2026-12-04", "2046-12-04"), false);
  assert.deepEqual(helpers.resolveDateRange([{x:["2010-01-01"]}], {}, "2126-12-04"),
    ["2010-01-01", "2126-12-04"]);
});
