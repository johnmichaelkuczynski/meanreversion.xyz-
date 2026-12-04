(function () {
  "use strict";

  var COLORS = { upper: "#bd554f", mean: "#56616f", lower: "#4f9165" };
  var DEFAULT_LABELS = {
    upper: "Upper trend",
    mean: "Mean trend",
    lower: "Lower trend"
  };
  var STORAGE_KEY = "mean-reversion-readout-layout-v1";

  function formatProbability(value, day, lastDate) {
    if (day && lastDate && day <= lastDate) return "Historical date — not a forecast";
    if (value === null || value === undefined || value === "") return "Not available";
    if (typeof value === "string") return value;
    var number = Number(value);
    if (!Number.isFinite(number)) return "Not available";
    if (number > 0 && number < 0.001) return "<0.1%";
    if (number < 1 && number > 0.999) return ">99.9%";
    return (number * 100).toFixed(1) + "%";
  }

  function formatPrice(value) {
    if (value === null || value === undefined || value === "") return "Not available";
    if (typeof value === "string" && value.trim()) {
      return value.charAt(0) === "$" ? value : value;
    }
    var number = Number(value);
    return Number.isFinite(number)
      ? "$" + number.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
      : "Not available";
  }

  function bandRowsFromPoint(point, lastDate) {
    var custom = point && point.customdata;
    if (!Array.isArray(custom) || custom.length < 7) return null;
    var day = String(custom[0] || "");
    return [
      { kind: "upper", label: DEFAULT_LABELS.upper, target_price: custom[1],
        hit_probability: custom[2], date: day, probability_text: formatProbability(custom[2], day, lastDate) },
      { kind: "mean", label: DEFAULT_LABELS.mean, target_price: custom[3],
        hit_probability: custom[4], date: day, probability_text: formatProbability(custom[4], day, lastDate) },
      { kind: "lower", label: DEFAULT_LABELS.lower, target_price: custom[5],
        hit_probability: custom[6], date: day, probability_text: formatProbability(custom[6], day, lastDate) }
    ];
  }

  function normalizeKind(kind) {
    var value = String(kind || "").toLowerCase();
    if (value === "median" || value === "center" || value === "centre") return "mean";
    return value;
  }

  function panelDimensions(width, height, expanded) {
    var w = Math.max(180, Number(width) || 380);
    var h = Math.max(110, Number(height) || 330);
    if (expanded) {
      w = Math.max(w, 480);
      h = Math.max(h, 390);
    }
    return { width: w, height: h };
  }

  function clampPanelPosition(x, y, width, height, bounds) {
    var maxX = Math.max(0, Number(bounds && bounds.width) - Number(width));
    var maxY = Math.max(0, Number(bounds && bounds.height) - Number(height));
    return {
      x: Math.max(0, Math.min(maxX, Number(x) || 0)),
      y: Math.max(0, Math.min(maxY, Number(y) || 0))
    };
  }

  function clampPanelGeometry(x, y, width, height, bounds) {
    var boundWidth = Math.max(1, Number(bounds && bounds.width) || 1);
    var boundHeight = Math.max(1, Number(bounds && bounds.height) || 1);
    var w = Math.max(Math.min(180, boundWidth), Math.min(boundWidth, Number(width) || 380));
    var h = Math.max(Math.min(110, boundHeight), Math.min(boundHeight, Number(height) || 330));
    var nextX = Number(x) || 0;
    var nextY = Number(y) || 0;
    // Preserve the far edge while growing a panel already near the right/bottom boundary.
    if (nextX + w > boundWidth) nextX = Math.max(0, boundWidth - w);
    if (nextY + h > boundHeight) nextY = Math.max(0, boundHeight - h);
    var position = clampPanelPosition(nextX, nextY, w, h, {
      width: boundWidth,
      height: boundHeight
    });
    return { x: position.x, y: position.y, width: w, height: h };
  }

  function hoverPosition(x, y, width, height, bounds) {
    var left = (Number(bounds.x) || 0) + 8;
    var top = (Number(bounds.y) || 0) + 8;
    var right = (Number(bounds.x) || 0) + bounds.width - 8;
    var bottom = (Number(bounds.y) || 0) + bounds.height - 8;
    var nextX = x + 16;
    var nextY = y + 16;
    if (nextX + width > right) nextX = x - width - 16;
    if (nextY + height > bottom) nextY = y - height - 16;
    return {
      x: Math.max(left, Math.min(Math.max(left, right - width), nextX)),
      y: Math.max(top, Math.min(Math.max(top, bottom - height), nextY))
    };
  }

  function parseIsoDay(value) {
    var match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value || ""));
    if (!match) return null;
    var year = Number(match[1]), month = Number(match[2]), day = Number(match[3]);
    var date = new Date(Date.UTC(year, month - 1, day));
    return date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 &&
      date.getUTCDate() === day ? date : null;
  }

  function isoDay(date) {
    if (!(date instanceof Date) || !Number.isFinite(date.getTime())) return "";
    return date.toISOString().slice(0, 10);
  }

  function dayDistance(from, to) {
    var start = parseIsoDay(from), end = parseIsoDay(to);
    return start && end ? Math.round((end.getTime() - start.getTime()) / 86400000) : null;
  }

  function addDays(day, days) {
    var date = parseIsoDay(day), count = Number(days);
    if (!date || !Number.isFinite(count)) return "";
    date.setUTCDate(date.getUTCDate() + Math.trunc(count));
    return isoDay(date);
  }

  function addCalendarYears(day, years) {
    var date = parseIsoDay(day), count = Number(years);
    if (!date || !Number.isFinite(count)) return "";
    var targetYear = date.getUTCFullYear() + Math.trunc(count);
    var month = date.getUTCMonth(), originalDay = date.getUTCDate();
    var lastDay = new Date(Date.UTC(targetYear, month + 1, 0)).getUTCDate();
    return isoDay(new Date(Date.UTC(targetYear, month, Math.min(originalDay, lastDay))));
  }

  function sliderDayForDate(anchor, maximum, date) {
    var maxDays = dayDistance(anchor, maximum), offset = dayDistance(anchor, date);
    if (maxDays === null || maxDays < 0 || offset === null) return null;
    return Math.max(0, Math.min(maxDays, offset));
  }

  function formatHorizonDays(days) {
    var count = Math.max(0, Math.trunc(Number(days) || 0));
    if (count === 0) return "0 years";
    if (count < 365) return count + (count === 1 ? " day" : " days");
    return (count / 365.2425).toFixed(1) + " years";
  }

  function horizonDayLimit(anchor, maximum) {
    var suppliedDays = dayDistance(anchor, maximum);
    var twentyYearDate = addCalendarYears(anchor, 20);
    var twentyYearDays = dayDistance(anchor, twentyYearDate);
    if (suppliedDays === null || twentyYearDays === null || suppliedDays < 0) return 0;
    return Math.min(suppliedDays, twentyYearDays);
  }

  function fitVisibleLogRange(data, startDate, endDate, floorTraceName) {
    var start = parseIsoDay(startDate), end = parseIsoDay(endDate);
    if (!start || !end || end < start) return null;
    var low = Infinity, high = -Infinity;
    (Array.isArray(data) ? data : []).forEach(function (trace, index) {
      if (!trace || trace.visible === false || trace.visible === "legendonly") return;
      var name = String(trace.name || "").toLowerCase();
      if (isSyntheticBuyFloor(trace) ||
          (floorTraceName && name === String(floorTraceName).toLowerCase())) return;
      var xs = Array.isArray(trace.x) ? trace.x : [];
      var ys = Array.isArray(trace.y) ? trace.y : [];
      ys.forEach(function (value, pointIndex) {
        var y = Number(value);
        if (!Number.isFinite(y) || y <= 0) return;
        if (xs.length) {
          var x = parseIsoDay(String(xs[pointIndex] || "").slice(0, 10));
          if (!x || x < start || x > end) return;
        }
        low = Math.min(low, y);
        high = Math.max(high, y);
      });
    });
    if (!Number.isFinite(low) || !Number.isFinite(high)) return null;
    var logLow = Math.log10(low), logHigh = Math.log10(high);
    var span = Math.max(0.08, logHigh - logLow);
    var padding = Math.max(0.035, span * 0.06);
    return { range: [logLow - padding, logHigh + padding], floor: Math.pow(10, logLow - padding) };
  }

  function cloneJson(value) {
    if (value === null || value === undefined) return value;
    return JSON.parse(JSON.stringify(value));
  }

  function fittedPriceAxis(axis, fit) {
    var values = [], labels = [];
    for (var i = 0; i < 6; i += 1) {
      var value = Math.pow(10, fit.range[0] + (fit.range[1] - fit.range[0]) * i / 5);
      if (!Number.isFinite(value) || value <= 0) continue;
      values.push(value);
      labels.push("$" + (value < 0.000001 ? value.toExponential(1) :
        value.toLocaleString("en-US", value < 0.01
          ? { maximumSignificantDigits: 2 }
          : { maximumFractionDigits: value < 1 ? 2 : value < 10 ? 1 : 0 })));
    }
    return Object.assign({}, axis || {}, {
      range: fit.range.slice(), autorange: false, tickmode: "array",
      tickvals: values, ticktext: labels
    });
  }

  function isSyntheticBuyFloor(trace) {
    var name = String(trace && trace.name || "").toLowerCase().replace(/[^a-z0-9]+/g, "");
    return name === "buyzoneplotfloor" || /synthetic.*floor/.test(name);
  }

  function isBelowBuyZone(trace) {
    return /below\s+buy\s+zone/i.test(String(trace && trace.name || ""));
  }

  function earliestTraceDate(data) {
    var earliest = null;
    (Array.isArray(data) ? data : []).forEach(function (trace) {
      if (!trace || !Array.isArray(trace.x)) return;
      trace.x.forEach(function (value) {
        var date = parseIsoDay(String(value || "").slice(0, 10));
        if (date && (!earliest || date < earliest)) earliest = date;
      });
    });
    return earliest ? isoDay(earliest) : "";
  }

  function resolveDateRange(data, xaxis, endDate) {
    var validEnd = parseIsoDay(endDate);
    if (!validEnd) return null;
    var explicitStart = xaxis && Array.isArray(xaxis.range)
      ? String(xaxis.range[0] || "").slice(0, 10) : "";
    var start = parseIsoDay(explicitStart) ? explicitStart : earliestTraceDate(data);
    if (!start) return null;
    if (start > endDate) {
      var earlier = earliestTraceDate(data);
      start = earlier && earlier < endDate ? earlier : endDate;
    }
    return [start, endDate];
  }

  function applyDateRange(layout, data, endDate) {
    layout.xaxis = Object.assign({}, layout.xaxis || {});
    var range = resolveDateRange(data, layout.xaxis, endDate);
    layout.xaxis.type = "date";
    layout.xaxis.autorange = false;
    if (range) layout.xaxis.range = range;
    else {
      delete layout.xaxis.range;
      layout.xaxis.autorange = true;
    }
    return range;
  }

  function traceIsForecast(trace) {
    var name = String(trace && trace.name || "").toLowerCase();
    if (/(actual|comparison|historical|buy.?zone|floor)/.test(name)) return false;
    if (/(upper|mean|lower|trend|channel|forecast)/.test(name)) return true;
    var custom = trace && Array.isArray(trace.customdata) ? trace.customdata : [];
    return custom.some(function (point) { return Array.isArray(point) && point.length >= 7; });
  }

  function composeFutureFigure(baseFigure, futureFigure, endDate, hiddenLegend) {
    var base = cloneJson(baseFigure || {}) || {};
    var future = cloneJson(futureFigure || {}) || {};
    var baseData = Array.isArray(base.data) ? base.data : [];
    var futureData = Array.isArray(future.data) ? future.data : [];
    var nextData = baseData.map(function (trace) {
      var key = String(trace && (trace.uid || trace.name) || "");
      if (isSyntheticBuyFloor(trace)) {
        var floorMatch = futureData.find(function (candidate) {
          return candidate && String(candidate.name || "") === String(trace.name || "") &&
            isSyntheticBuyFloor(candidate);
        });
        if (floorMatch) {
          var floorCopy = cloneJson(floorMatch);
          if (trace.uid) floorCopy.uid = trace.uid;
          if (hiddenLegend && hiddenLegend[key]) floorCopy.visible = "legendonly";
          return floorCopy;
        }
      }
      if (isBelowBuyZone(trace)) {
        var lowerMatch = futureData.find(function (candidate) {
          return candidate && isBelowBuyZone(candidate);
        });
        if (lowerMatch) {
          var lowerCopy = cloneJson(lowerMatch);
          if (trace.uid) lowerCopy.uid = trace.uid;
          if (hiddenLegend && hiddenLegend[String(trace.uid || trace.name || "")]) {
            lowerCopy.visible = "legendonly";
          }
          return lowerCopy;
        }
      }
      if (!traceIsForecast(trace)) {
        if (hiddenLegend && hiddenLegend[key]) trace.visible = "legendonly";
        return trace;
      }
      var match = futureData.find(function (candidate) {
        return candidate && trace && candidate.name === trace.name;
      });
      if (!match) {
        if (hiddenLegend && hiddenLegend[key]) trace.visible = "legendonly";
        return trace;
      }
      var replacement = cloneJson(match);
      if (trace.uid) replacement.uid = trace.uid;
      if (hiddenLegend && hiddenLegend[String(trace.uid || trace.name || "")]) replacement.visible = "legendonly";
      return replacement;
    });
    // If a forecast is prepared but the selected-date figure has no counterpart,
    // append only recognized forecast traces; actual/comparison traces stay untouched.
    futureData.forEach(function (trace) {
      if (isSyntheticBuyFloor(trace)) {
        if (!nextData.some(isSyntheticBuyFloor)) {
          var floorCopy = cloneJson(trace);
          var floorKey = String(floorCopy.uid || floorCopy.name || "");
          if (hiddenLegend && hiddenLegend[floorKey]) floorCopy.visible = "legendonly";
          nextData.push(floorCopy);
        }
        return;
      }
      if (isBelowBuyZone(trace)) {
        if (!nextData.some(isBelowBuyZone)) {
          var lowerCopy = cloneJson(trace);
          var lowerKey = String(lowerCopy.uid || lowerCopy.name || "");
          if (hiddenLegend && hiddenLegend[lowerKey]) lowerCopy.visible = "legendonly";
          nextData.push(lowerCopy);
        }
        return;
      }
      if (!traceIsForecast(trace)) return;
      if (!nextData.some(function (item) { return item && item.name === trace.name; })) {
        var copy = cloneJson(trace);
        if (hiddenLegend && hiddenLegend[String(copy.uid || copy.name || "")]) copy.visible = "legendonly";
        nextData.push(copy);
      }
    });
    var layout = Object.assign({}, base.layout || {});
    layout.xaxis = Object.assign({}, layout.xaxis || {});
    var dateRange = applyDateRange(layout, nextData, endDate);
    var axis = layout.yaxis || {};
    var isLog = axis.type === "log";
    var fit = isLog && dateRange ? fitVisibleLogRange(nextData, dateRange[0], endDate) : null;
    if (fit) {
      layout.yaxis = fittedPriceAxis(axis, fit);
      nextData.forEach(function (trace) {
        if (isSyntheticBuyFloor(trace) && Array.isArray(trace.y)) {
          trace.y = trace.y.map(function () { return fit.floor; });
        }
      });
    }
    base.data = nextData;
    base.layout = layout;
    return base;
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = {
      formatProbability: formatProbability,
      formatPrice: formatPrice,
      bandRowsFromPoint: bandRowsFromPoint,
      panelDimensions: panelDimensions,
      clampPanelPosition: clampPanelPosition,
      clampPanelGeometry: clampPanelGeometry,
      hoverPosition: hoverPosition,
      parseIsoDay: function (value) { var date = parseIsoDay(value); return date ? isoDay(date) : null; },
      dayDistance: dayDistance,
      addDays: addDays,
      addCalendarYears: addCalendarYears,
      sliderDayForDate: sliderDayForDate,
      formatHorizonDays: formatHorizonDays,
      horizonDayLimit: horizonDayLimit,
      fitVisibleLogRange: fitVisibleLogRange,
      fittedPriceAxis: fittedPriceAxis,
      composeFutureFigure: composeFutureFigure,
      earliestTraceDate: earliestTraceDate,
      resolveDateRange: resolveDateRange,
      futureDataAvailability: futureDataAvailability,
      isValidProjectionDate: isValidProjectionDate,
      figureReachesDate: figureReachesDate
    };
  }
  if (typeof window === "undefined" || typeof document === "undefined") return;

  var workspace = document.getElementById("workspace");
  var stage = document.getElementById("plot-stage");
  var chart = document.getElementById("chart");
  var panel = document.getElementById("readout");
  var mobilePanel = document.getElementById("mobile-readout");
  var currentRows = document.getElementById("band-rows");
  var hoverReadout = document.getElementById("hover-readout");
  var hoverHeading = document.getElementById("hover-heading");
  var hoverRows = document.getElementById("hover-band-rows");
  var symbolNode = document.getElementById("panel-symbol");
  var dateNode = document.getElementById("panel-date");
  var runtimeError = document.getElementById("runtime-error");
  var collapseButton = document.getElementById("collapse-button");
  var expandButton = document.getElementById("expand-button");
  var pinButton = document.getElementById("pin-button");
  var returnButton = document.getElementById("return-button");
  var dockButton = document.getElementById("dock-button");
  var smallerButton = document.getElementById("smaller-button");
  var largerButton = document.getElementById("larger-button");
  var dragHandle = document.getElementById("drag-handle");
  var resizeHandle = document.getElementById("resize-handle");
  var controlsOpenButton = document.getElementById("chart-controls-open");
  var controlsPanel = document.getElementById("future-controls");
  var controlsHandle = document.getElementById("future-controls-handle");
  var controlsClose = document.getElementById("future-controls-close");
  var futureSlider = document.getElementById("future-years");
  var futureDateInput = document.getElementById("future-date");
  var futureYearsValue = document.getElementById("future-years-value");
  var futureMinLabel = document.getElementById("future-min-label");
  var futureMaxLabel = document.getElementById("future-max-label");
  var futureHorizonLabel = document.getElementById("future-horizon-label");
  var futureControlError = document.getElementById("future-control-error");
  var futureResizeHandle = document.getElementById("future-controls-resize");
  var fitPricesButton = document.getElementById("fit-prices-button");
  var restoreViewButton = document.getElementById("restore-view-button");
  var presetTodayButton = document.getElementById("preset-today");
  var presetThreeYearsButton = document.getElementById("preset-three-years");
  var presetTwentyYearsButton = document.getElementById("preset-twenty-years");

  var latestArgs = null;
  var initialRows = [];
  var pinned = false;
  var expanded = false;
  var collapsed = false;
  var floating = false;
  var manualSize = false;
  var activeDate = "";
  var identityKey = "";
  var panelPosition = { x: 16, y: 24 };
  var lastDate = "";
  var chartHeight = 520;
  var resizeObserver = null;
  var savedNormalSize = null;
  var storage = null;
  var hoverIdentity = "";
  var pointer = null;
  var draftDate = "";
  var pendingActionId = null;
  var sliderGestureActive = false;
  var actionCounter = 0;
  var futureSymbol = "";
  var legendHidden = {};
  var chartSymbol = "";
  var controlsPosition = { x: null, y: 54 };
  var controlsSize = { width: 320, height: 300 };

  function post(type, extra) {
    var message = Object.assign({ isStreamlitMessage: true, type: type }, extra || {});
    window.parent.postMessage(message, "*");
  }

  function readStorage() {
    try {
      storage = window.sessionStorage;
      if (!storage) return null;
      var raw = storage.getItem(STORAGE_KEY);
      if (!raw) return null;
      var value = JSON.parse(raw);
      return value && typeof value === "object" ? value : null;
    } catch (error) {
      storage = null;
      return null;
    }
  }

  function saveLayout() {
    if (!storage) return;
    try {
      var rect = panel.getBoundingClientRect();
      var data = {
        floating: floating,
        manualSize: manualSize,
        x: panelPosition.x,
        y: panelPosition.y,
        width: Math.round(rect.width || panel.offsetWidth || 420),
        height: Math.round(parseFloat(panel.style.height) || rect.height || panel.offsetHeight || 380),
        expanded: expanded,
        collapsed: collapsed,
        normalWidth: savedNormalSize && savedNormalSize.width,
        normalHeight: savedNormalSize && savedNormalSize.height,
        dockWidth: panel.style.width || ""
      };
      storage.setItem(STORAGE_KEY, JSON.stringify(data));
    } catch (error) {
      // Storage may be disabled or full; the component remains fully usable for this visit.
    }
  }

  var persisted = readStorage();
  if (persisted) {
    floating = Boolean(persisted.floating);
    manualSize = Boolean(persisted.manualSize);
    panelPosition = {
      x: Number.isFinite(Number(persisted.x)) ? Number(persisted.x) : 16,
      y: Number.isFinite(Number(persisted.y)) ? Number(persisted.y) : 24
    };
    expanded = Boolean(persisted.expanded);
    collapsed = Boolean(persisted.collapsed);
    if (Number(persisted.normalWidth) > 0 && Number(persisted.normalHeight) > 0) {
      savedNormalSize = {
        width: Number(persisted.normalWidth),
        height: Number(persisted.normalHeight)
      };
    }
    if (manualSize || floating || expanded) {
      if (persisted.dockWidth) panel.style.width = String(persisted.dockWidth);
      if (Number(persisted.width) > 0) panel.style.width = Math.round(Number(persisted.width)) + "px";
      if (Number(persisted.height) > 0) panel.style.height = Math.round(Number(persisted.height)) + "px";
    }
  }

  function setFrameHeight() {
    var mobile = window.matchMedia("(max-width: 720px)").matches;
    var legacyTotal = mobile
      ? chartHeight + (mobilePanel.offsetHeight || 0) + 20
      : Math.max(Number(latestArgs && latestArgs.readout_height) || 640,
          chartHeight + 24, expanded && !collapsed ? 824 : 0);
    // Use the real docked panel size when the browser exposes layout metrics. This keeps
    // the docked readout reachable in Streamlit while remaining safe in non-layout hosts.
    var hasLayoutMetric = typeof panel.scrollHeight === "number" && panel.scrollHeight > 0;
    var dockedTotal = hasLayoutMetric && !floating && !panel.hidden
      ? chartHeight + (panel.offsetHeight || 0) + 24
      : 0;
    post("streamlit:setFrameHeight", { height: Math.ceil(Math.max(legacyTotal, dockedTotal)) });
  }

  function safeColor(kind, candidate) {
    if (COLORS[kind]) return COLORS[kind];
    return /^#[0-9a-f]{3,8}$/i.test(String(candidate || "")) ? candidate : COLORS.mean;
  }

  function normalizedRows(rows, day) {
    var source = Array.isArray(rows) ? rows : [];
    var order = ["upper", "mean", "lower"];
    return order.map(function (kind) {
      var row = source.find(function (item) { return item && normalizeKind(item.kind) === kind; });
      if (!row) {
        return { kind: kind, label: DEFAULT_LABELS[kind], target_price: null,
          hit_probability: null, date: day };
      }
      return Object.assign({}, row, {
        kind: kind,
        label: row.label || DEFAULT_LABELS[kind],
        date: row.date || day
      });
    });
  }

  function makeElement(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = String(text);
    return node;
  }

  function fillRows(container, rows, day) {
    container.replaceChildren();
    normalizedRows(rows, day).forEach(function (row) {
      var section = makeElement("section", "band-row");
      section.dataset.kind = row.kind;
      section.style.setProperty("--band-color", safeColor(row.kind, row.color));
      var label = makeElement("span", "band-label", row.label);
      var price = makeElement("strong", "band-price", "Price: " + formatPrice(row.target_price));
      var probabilityText = row.probability_text !== undefined
        ? row.probability_text
        : formatProbability(row.hit_probability, row.date || day, lastDate);
      var probability = makeElement("span", "band-probability", "Probability: " + probabilityText);
      probability.title = "Probability of hitting this price by or before the displayed date";
      section.append(label, price, probability);
      container.appendChild(section);
    });
  }

  function renderRows(rows, day) {
    fillRows(currentRows, rows, day);
    setFrameHeight();
  }

  function hideHoverReadout() {
    hoverReadout.hidden = true;
    hoverIdentity = "";
  }

  function visibleStageBounds() {
    var rect = stage.getBoundingClientRect();
    var width = rect.width || stage.clientWidth;
    var height = rect.height || chartHeight;
    var left = Math.max(0, -rect.left);
    var top = Math.max(0, -rect.top);
    var right = Math.min(width, (window.innerWidth || width) - rect.left);
    var bottom = Math.min(height, (window.innerHeight || height) - rect.top);
    // A Streamlit iframe can be taller than the currently visible part of the
    // parent page. Keep the hover card in that visible part, not below the fold.
    try {
      var frame = window.frameElement;
      if (frame) {
        var frameRect = frame.getBoundingClientRect();
        var scaleX = frameRect.width / window.innerWidth || 1;
        var scaleY = frameRect.height / window.innerHeight || 1;
        left = Math.max(left, -frameRect.left / scaleX - rect.left);
        top = Math.max(top, -frameRect.top / scaleY - rect.top);
        right = Math.min(right, (window.parent.innerWidth - frameRect.left) / scaleX - rect.left);
        bottom = Math.min(bottom, (window.parent.innerHeight - frameRect.top) / scaleY - rect.top);
      }
    } catch (error) { /* Cross-origin hosts still use the component viewport. */ }
    return { x: left, y: top, width: Math.max(1, right-left), height: Math.max(1, bottom-top) };
  }

  function rememberPointer(event) {
    if (event && Number.isFinite(event.clientX) && Number.isFinite(event.clientY)) {
      pointer = { x: event.clientX, y: event.clientY };
    }
  }

  function positionHoverReadout() {
    if (hoverReadout.hidden) return;
    var rect = stage.getBoundingClientRect();
    var bounds = visibleStageBounds();
    hoverReadout.style.width = Math.min(370, Math.max(180, bounds.width-16)) + "px";
    var location = pointer || { x: rect.left + bounds.width/2, y: rect.top + bounds.height/2 };
    var position = hoverPosition(location.x-rect.left, location.y-rect.top,
      hoverReadout.offsetWidth, hoverReadout.offsetHeight, bounds);
    hoverReadout.style.left = position.x + "px";
    hoverReadout.style.top = position.y + "px";
  }

  function showHoverReadout(point, event) {
    var rows = bandRowsFromPoint(point, lastDate);
    if (!rows || !latestArgs) {
      hideHoverReadout();
      return;
    }
    rememberPointer(event);
    var day = String(point.customdata[0] || "");
    var identity = String(latestArgs.symbol || "") + "\u0000" + day;
    if (identity !== hoverIdentity) {
      hoverHeading.textContent = String(latestArgs.symbol || "Stock") + " · " + day;
      fillRows(hoverRows, rows, day);
      hoverIdentity = identity;
    }
    hoverReadout.hidden = false;
    positionHoverReadout();
  }

  function setDateText(day, source) {
    activeDate = String(day || "");
    var prefix = source === "hover" ? "Hovered date" :
      source === "pinned" ? "Pinned date" : "Selected date";
    dateNode.textContent = activeDate ? prefix + ": " + activeDate : prefix + " unavailable";
  }

  function setPinned(value) {
    pinned = Boolean(value);
    pinButton.textContent = pinned ? "Unpin" : "Pin";
    pinButton.setAttribute("aria-pressed", String(pinned));
  }

  function showPoint(point, pin) {
    if (!latestArgs || !point) return;
    var rows = bandRowsFromPoint(point, lastDate);
    if (!rows) return;
    var day = String(point.customdata[0] || "");
    if (pin) setPinned(true);
    if (pinned && !pin) return;
    setDateText(day, pinned ? "pinned" : "hover");
    renderRows(rows, day);
  }

  function returnToSelected() {
    if (!latestArgs) return;
    setPinned(false);
    var day = String(latestArgs.selected_date || "");
    setDateText(day, "selected");
    renderRows(initialRows, day);
  }

  function stageBounds() {
    return {
      width: Math.max(1, stage.clientWidth || stage.getBoundingClientRect().width || 1),
      height: Math.max(1, stage.clientHeight || chartHeight || 1)
    };
  }

  function positionPanel() {
    if (!floating) return;
    var bounds = stageBounds();
    var width = panel.offsetWidth || 420;
    var height = panel.offsetHeight || 380;
    var geometry = clampPanelGeometry(panelPosition.x, panelPosition.y, width, height, bounds);
    panelPosition = { x: geometry.x, y: geometry.y };
    panel.style.width = geometry.width + "px";
    if (!collapsed) panel.style.height = geometry.height + "px";
    panel.style.left = geometry.x + "px";
    panel.style.top = geometry.y + "px";
    panel.style.right = "auto";
  }

  function mountPanel() {
    if (floating) {
      if (panel.parentElement !== stage) stage.appendChild(panel);
      panel.classList.toggle("is-floating", true);
      panel.classList.toggle("is-docked", false);
      panel.style.width = panel.style.width || "420px";
      panel.style.height = panel.style.height || "380px";
      positionPanel();
    } else {
      if (panel.parentElement !== workspace) workspace.appendChild(panel);
      panel.classList.toggle("is-floating", false);
      panel.classList.toggle("is-docked", true);
      panel.style.left = "";
      panel.style.top = "";
      panel.style.right = "";
      panel.style.height = !manualSize && !expanded ? "auto" : panel.style.height || "auto";
      panel.style.maxHeight = "";
      panel.style.width = panel.style.width || "";
    }
    dockButton.textContent = floating ? "Dock below chart" : "Float over chart";
    dockButton.setAttribute("aria-pressed", String(floating));
  }

  function applyVisualState() {
    stage.style.minHeight = chartHeight + "px";
    [panel, mobilePanel].forEach(function (node) {
      node.classList.toggle("is-expanded", expanded);
      node.classList.toggle("is-collapsed", collapsed);
    });
    expandButton.textContent = expanded ? "Restore" : "Expand";
    expandButton.setAttribute("aria-pressed", String(expanded));
    collapseButton.textContent = collapsed ? "Show readout" : "Collapse";
    collapseButton.setAttribute("aria-expanded", String(!collapsed));
    mountPanel();
    positionPanel();
    saveLayout();
    setFrameHeight();
  }

  function setupChartEvents() {
    if (chart.__meanReversionEventsReady) return;
    chart.__meanReversionEventsReady = true;
    chart.on("plotly_hover", function (event) {
      if (!event || !event.points || !event.points.length) return;
      var point = event.points[0];
      if (point && point.customdata && Array.isArray(point.customdata) && point.customdata.length >= 7) {
        // The cursor readout is independent of the optional pinned/docked panel.
        showHoverReadout(point, event.event);
        showPoint(point, false);
      } else {
        hideHoverReadout();
      }
    });
    chart.on("plotly_unhover", hideHoverReadout);
    chart.addEventListener("pointermove", function (event) {
      rememberPointer(event);
      positionHoverReadout();
    });
    chart.addEventListener("pointerdown", rememberPointer);
    chart.addEventListener("pointerleave", hideHoverReadout);
    chart.on("plotly_click", function (event) {
      if (!event || !event.points || !event.points.length) return;
      var point = event.points[0];
      if (point && point.customdata && Array.isArray(point.customdata) && point.customdata.length >= 7) {
        showHoverReadout(point, event.event);
        showPoint(point, true);
      }
    });
    chart.on("plotly_restyle", function (update, indices) {
      if (!update || !update.visible) return;
      (Array.isArray(indices) ? indices : []).forEach(function (index, offset) {
        var trace = chart.data && chart.data[index];
        if (!trace) return;
        var visibility = Array.isArray(update.visible) ? update.visible[offset] : update.visible;
        var key = String(trace.uid || trace.name || "");
        if (key) legendHidden[key] = visibility === "legendonly" || visibility === false;
      });
    });
  }

  function controlContract(args) {
    return args && args.future_controls && typeof args.future_controls === "object"
      ? args.future_controls : {};
  }

  function hasUsableFigureData(figure) {
    var traces = figure && Array.isArray(figure.data) ? figure.data : [];
    return traces.some(function (trace) {
      return trace && Array.isArray(trace.x) && Array.isArray(trace.y) &&
        trace.x.some(function (value) {
          return Boolean(parseIsoDay(String(value || "").slice(0, 10)));
        }) && trace.y.length > 0;
    });
  }

  function figureReachesDate(figure, targetDate) {
    var traces = figure && Array.isArray(figure.data) ? figure.data : [];
    return traces.some(function (trace) {
      return trace && Array.isArray(trace.x) && trace.x.some(function (value) {
        var day = String(value || "").slice(0, 10);
        return Boolean(parseIsoDay(day) && day >= targetDate);
      });
    });
  }

  function futureDataAvailability(args) {
    var contract = controlContract(args);
    var maxDays = dayDistance(contract.anchor_date, contract.maximum_date);
    var hasPrimary = hasUsableFigureData(args && args.figure);
    var hasPrepared = hasUsableFigureData(args && args.future_figure) &&
      maxDays !== null && maxDays > 0 &&
      Boolean(parseIsoDay(contract.anchor_date) && parseIsoDay(contract.maximum_date)) &&
      figureReachesDate(args.future_figure, String(contract.maximum_date));
    return { hasAnyData: hasPrimary || hasUsableFigureData(args && args.future_figure),
      hasPreparedFuture: hasPrepared };
  }

  function isValidProjectionDate(day, anchor, maximum) {
    return Boolean(parseIsoDay(day) && parseIsoDay(anchor) && String(day) >= String(anchor) &&
      (!maximum || parseIsoDay(maximum) && String(day) <= String(maximum)));
  }

  function updateFutureControls(args, day) {
    var contract = controlContract(args);
    var anchor = String(contract.anchor_date || "");
    var maximum = String(contract.maximum_date || "");
    var active = String(day || args.selected_date || contract.default_date || "");
    var requestedOffset = sliderDayForDate(anchor, maximum, active);
    var availability = futureDataAvailability(args);
    var hasAnyData = availability.hasAnyData;
    var hasPreparedFuture = availability.hasPreparedFuture;
    var bounded = hasPreparedFuture ? horizonDayLimit(anchor, maximum) : 0;
    var sliderMaximumDate = hasPreparedFuture ? addDays(anchor, bounded) : maximum;
    var offset = requestedOffset === null ? null : Math.min(requestedOffset, bounded);
    var outside = offset === null || active < anchor || active > sliderMaximumDate;
    futureSlider.max = String(bounded);
    futureSlider.value = String(hasPreparedFuture
      ? (offset === null ? (active > sliderMaximumDate ? bounded : 0) : offset) : 0);
    futureSlider.disabled = !hasPreparedFuture;
    futureMinLabel.textContent = "0 years";
    futureMaxLabel.textContent = hasPreparedFuture ? formatHorizonDays(bounded) : "Unavailable";
    futureSlider.setAttribute("aria-valuetext", active + (outside ? ", custom horizon" : ""));
    futureDateInput.value = parseIsoDay(active) ? active : "";
    var horizonLabel = formatHorizonDays(futureSlider.value);
    futureYearsValue.textContent = !hasAnyData ? "Unavailable" :
      !hasPreparedFuture ? "Prepared range unavailable" :
        horizonLabel;
    futureDateInput.min = anchor || "";
    futureDateInput.max = maximum || "";
    futureDateInput.disabled = !hasAnyData;
    presetTodayButton.disabled = !hasAnyData;
    presetThreeYearsButton.disabled = !hasPreparedFuture ||
      bounded < dayDistance(anchor, addCalendarYears(anchor, 3));
    presetTwentyYearsButton.disabled = !hasPreparedFuture ||
      bounded < dayDistance(anchor, addCalendarYears(anchor, 20));
    fitPricesButton.disabled = !hasAnyData;
    restoreViewButton.disabled = !hasAnyData;
    futureHorizonLabel.textContent = !hasAnyData
      ? "Future projection unavailable"
      : outside
        ? "Custom horizon: " + (active || "date unavailable") +
          (hasPreparedFuture ? " · slider capped at prepared maximum" : " · prepared future data unavailable")
        : !hasPreparedFuture
          ? "Prepared future data unavailable" + (active ? " · current end date " + active : "")
          : "End date: " + (active || "unavailable");
    futureControlError.textContent = String(contract.error || (!hasAnyData
      ? "No chart data was supplied; projection controls are unavailable."
      : !hasPreparedFuture
        ? "Prepared future data is unavailable through the advertised maximum. Custom end dates remain available."
        : ""));
    return { hasAnyData: hasAnyData, hasPreparedFuture: Boolean(hasPreparedFuture), anchor: anchor, maximum: maximum };
  }

  function nextActionId() {
    actionCounter += 1;
    return "mean-reversion-" + Date.now().toString(36) + "-" + actionCounter.toString(36);
  }

  function sendProjectionAction(action, day) {
    if (!latestArgs) return;
    if (action === "projection") {
      var contract = controlContract(latestArgs);
      var anchor = String(contract.anchor_date || "");
      if (!isValidProjectionDate(day, anchor, contract.maximum_date) ||
          (!hasUsableFigureData(latestArgs.figure) && !hasUsableFigureData(latestArgs.future_figure))) {
        futureControlError.textContent = "Choose a date between " + anchor + " and " +
          contract.maximum_date + ". Use the date picker above the chart for longer custom dates.";
        return false;
      }
    }
    var id = nextActionId();
    pendingActionId = id;
    post("streamlit:setComponentValue", {
      value: action === "projection"
        ? { action: "projection", date: day, symbol: latestArgs.symbol, id: id }
        : { action: "restore_view", symbol: latestArgs.symbol, id: id },
      dataType: "json"
    });
    return true;
  }

  function applyDraftDate(day, commit) {
    if (!parseIsoDay(day) || !latestArgs) return;
    var contract = controlContract(latestArgs);
    if (!isValidProjectionDate(day, contract.anchor_date, contract.maximum_date) ||
        (!hasUsableFigureData(latestArgs.figure) && !hasUsableFigureData(latestArgs.future_figure))) {
      futureControlError.textContent = "Choose a date between " + contract.anchor_date + " and " +
        contract.maximum_date + ". Use the date picker above the chart for longer custom dates.";
      futureDateInput.value = draftDate || "";
      return;
    }
    draftDate = day;
    updateFutureControls(latestArgs, draftDate);
    renderPlot(latestArgs, draftDate);
    if (commit) sendProjectionAction("projection", draftDate);
    return true;
  }

  function currentLegendHidden() {
    if (chart.data && latestArgs && chartSymbol === String(latestArgs.symbol || "")) {
      chart.data.forEach(function (trace) {
        var key = String(trace && (trace.uid || trace.name) || "");
        if (key && (trace.visible === "legendonly" || trace.visible === false)) legendHidden[key] = true;
        else if (key && Object.prototype.hasOwnProperty.call(legendHidden, key) &&
                 trace.visible !== "legendonly" && trace.visible !== false) legendHidden[key] = false;
      });
    }
    return legendHidden;
  }

  function renderPlot(args, requestedDate) {
    if (!window.Plotly) {
      if (window.__plotlyLoadFailed) runtimeError.hidden = false;
      return;
    }
    var contract = controlContract(args);
    var activeDate = String(requestedDate || draftDate || args.selected_date || "");
    var maxDate = String(contract.maximum_date || "");
    var hiddenState = currentLegendHidden();
    var prepared = Boolean(futureDataAvailability(args).hasPreparedFuture && parseIsoDay(activeDate) &&
      parseIsoDay(maxDate) && activeDate <= maxDate);
    var figure = prepared
      ? composeFutureFigure(args.figure, args.future_figure, activeDate, hiddenState)
      : cloneJson(args.figure || {}) || {};
    var data = Array.isArray(figure.data) ? figure.data : [];
    data.forEach(function (trace) {
      var key = String(trace && (trace.uid || trace.name) || "");
      if (hiddenState[key]) trace.visible = "legendonly";
    });
    var layout = cloneJson(figure.layout || {}) || {};
    var dateRange = null;
    if (parseIsoDay(activeDate)) {
      dateRange = applyDateRange(layout, data, activeDate);
    }
    if (layout.yaxis && layout.yaxis.type === "log" && dateRange) {
      var fitted = fitVisibleLogRange(data, dateRange[0], activeDate);
      if (fitted) {
        layout.yaxis = fittedPriceAxis(layout.yaxis, fitted);
        data.forEach(function (trace) {
          if (isSyntheticBuyFloor(trace) && Array.isArray(trace.y)) {
            trace.y = trace.y.map(function () { return fitted.floor; });
          }
        });
      }
    }
    chartHeight = Math.max(520, Number(args.readout_height) || 640, Number(layout.height) || 520);
    layout.height = chartHeight;
    chart.style.height = chartHeight + "px";
    chart.style.minHeight = chartHeight + "px";
    var config = Object.assign({}, figure.config || {}, args.config || {});
    if (config.displaylogo === undefined) config.displaylogo = false;
    if (config.scrollZoom === undefined) config.scrollZoom = true;
    // The parent supplies an immutable figure; only its own band hover settings are used.
    window.Plotly.react(chart, data, layout, config).then(function () {
      chartSymbol = String(args.symbol || "");
      runtimeError.hidden = true;
      setupChartEvents();
      setFrameHeight();
    }).catch(function () {
      runtimeError.hidden = false;
    });
  }

  function receiveRender(args) {
    args = args || {};
    hideHoverReadout();
    var nextSymbol = String(args.symbol || "");
    var nextDate = String(args.selected_date || "");
    var contract = controlContract(args);
    if (futureSymbol !== nextSymbol) {
      futureSymbol = nextSymbol;
      pendingActionId = null;
      sliderGestureActive = false;
      draftDate = nextDate;
      legendHidden = {};
    } else if (pendingActionId && contract.acknowledged_action_id === pendingActionId) {
      pendingActionId = null;
      draftDate = nextDate || draftDate;
    } else if (!pendingActionId && !sliderGestureActive && nextDate) {
      draftDate = nextDate;
    }
    if (!draftDate) draftDate = String(contract.default_date || nextDate || "");
    var nextIdentity = nextSymbol + "\u0000" + nextDate;
    var changed = identityKey !== nextIdentity;
    latestArgs = args;
    lastDate = String(args.last_date || "");
    initialRows = normalizedRows(args.rows, nextDate);
    var hasBands = Boolean(nextSymbol && Array.isArray(args.rows) && args.rows.length);
    panel.hidden = !hasBands;
    mobilePanel.hidden = true;
    symbolNode.textContent = nextSymbol || "Stock";
    if (changed || (!pinned && activeDate === nextDate)) {
      identityKey = nextIdentity;
      setPinned(false);
      setDateText(nextDate, "selected");
      renderRows(initialRows, nextDate);
    }
    applyVisualState();
    updateFutureControls(args, draftDate);
    renderPlot(args, draftDate);
  }

  function currentPanelSize() {
    var rect = panel.getBoundingClientRect();
    return {
      width: Math.max(180, rect.width || panel.offsetWidth || 420),
      height: Math.max(110, rect.height || panel.offsetHeight || 380)
    };
  }

  function setFloating(nextFloating) {
    var rect = panel.getBoundingClientRect();
    if (nextFloating && !floating) {
      var stageRect = stage.getBoundingClientRect();
      panelPosition = {
        x: Math.max(0, rect.left - stageRect.left),
        y: Math.max(0, rect.top - stageRect.top)
      };
      panel.style.width = Math.min(420, stageBounds().width) + "px";
      panel.style.height = Math.min(380, stageBounds().height) + "px";
    }
    floating = Boolean(nextFloating);
    if (!floating) {
      manualSize = false;
      panelPosition = { x: 0, y: 0 };
      panel.style.left = "";
      panel.style.top = "";
      panel.style.right = "";
      panel.style.height = "auto";
      panel.style.width = "";
    }
    applyVisualState();
  }

  function resizePanel(width, height, x, y) {
    if (collapsed) return;
    manualSize = true;
    var bounds = stageBounds();
    var size = panelDimensions(width, height, false);
    if (floating) {
      var old = panelPosition || { x: 0, y: 0 };
      var geometry = clampPanelGeometry(
        x === undefined ? old.x : x,
        y === undefined ? old.y : y,
        size.width,
        size.height,
        bounds
      );
      panelPosition = { x: geometry.x, y: geometry.y };
      panel.style.width = geometry.width + "px";
      panel.style.height = geometry.height + "px";
      positionPanel();
    } else {
      var maxWidth = Math.max(180, bounds.width);
      panel.style.width = Math.min(maxWidth, size.width) + "px";
      panel.style.height = Math.min(Math.max(110, bounds.height), size.height) + "px";
    }
    // Resizing may wrap the controls onto additional rows. Keep every action
    // reachable, and scroll the price rows instead of clipping the toolbar.
    var controls = document.getElementById("panel-actions");
    var minimumHeight = (dragHandle.offsetHeight || 64) + (controls.offsetHeight || 80) + 48;
    if (parseFloat(panel.style.height) < minimumHeight) {
      panel.style.height = minimumHeight + "px";
      if (floating) positionPanel();
    }
    saveLayout();
    setFrameHeight();
  }

  function startDrag(event) {
    if (!floating || event.button !== 0) return;
    if (event.target && event.target.closest && event.target.closest("button")) return;
    event.preventDefault();
    var bounds = panel.getBoundingClientRect();
    var stageRect = stage.getBoundingClientRect();
    var originX = event.clientX;
    var originY = event.clientY;
    var startX = bounds.left - stageRect.left;
    var startY = bounds.top - stageRect.top;
    var pointerId = event.pointerId;
    if (dragHandle.setPointerCapture && pointerId !== undefined) {
      try { dragHandle.setPointerCapture(pointerId); } catch (error) { /* Optional host support. */ }
    }
    function move(moveEvent) {
      if (moveEvent.pointerId !== undefined && pointerId !== undefined && moveEvent.pointerId !== pointerId) return;
      var geometry = clampPanelGeometry(
        startX + moveEvent.clientX - originX,
        startY + moveEvent.clientY - originY,
        panel.offsetWidth || bounds.width,
        panel.offsetHeight || bounds.height,
        stageBounds()
      );
      panelPosition = { x: geometry.x, y: geometry.y };
      panel.style.left = geometry.x + "px";
      panel.style.top = geometry.y + "px";
    }
    function stop(stopEvent) {
      if (stopEvent && stopEvent.pointerId !== undefined && pointerId !== undefined && stopEvent.pointerId !== pointerId) return;
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
      if (dragHandle.releasePointerCapture && pointerId !== undefined) {
        try { dragHandle.releasePointerCapture(pointerId); } catch (error) { /* Capture may already be lost. */ }
      }
      saveLayout();
    }
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
  }

  function startResize(event) {
    if (collapsed || event.button !== 0) return;
    event.preventDefault();
    var size = currentPanelSize();
    var startX = event.clientX;
    var startY = event.clientY;
    var origin = panelPosition || { x: 0, y: 0 };
    var pointerId = event.pointerId;
    if (resizeHandle.setPointerCapture && pointerId !== undefined) {
      try { resizeHandle.setPointerCapture(pointerId); } catch (error) { /* Optional host support. */ }
    }
    function move(moveEvent) {
      if (moveEvent.pointerId !== undefined && pointerId !== undefined && moveEvent.pointerId !== pointerId) return;
      resizePanel(
        size.width + moveEvent.clientX - startX,
        size.height + moveEvent.clientY - startY,
        origin.x,
        origin.y
      );
    }
    function stop(stopEvent) {
      if (stopEvent && stopEvent.pointerId !== undefined && pointerId !== undefined && stopEvent.pointerId !== pointerId) return;
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
      if (resizeHandle.releasePointerCapture && pointerId !== undefined) {
        try { resizeHandle.releasePointerCapture(pointerId); } catch (error) { /* Capture may already be lost. */ }
      }
      saveLayout();
    }
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
  }

  function setControlsOpen(open) {
    controlsPanel.hidden = !open;
    controlsOpenButton.setAttribute("aria-expanded", String(Boolean(open)));
    if (open) {
      var bounds = stageBounds();
      controlsPosition.x = Math.max(0, Math.min(bounds.width - controlsPanel.offsetWidth,
        controlsPosition.x === null ? bounds.width - controlsPanel.offsetWidth - 12 : controlsPosition.x));
      controlsPosition.y = Math.max(0, Math.min(bounds.height - 80, controlsPosition.y));
      controlsPanel.style.left = controlsPosition.x + "px";
      controlsPanel.style.top = controlsPosition.y + "px";
      controlsPanel.style.right = "auto";
    }
  }

  function dragControls(event) {
    if (event.button !== 0 || (event.target && event.target.closest && event.target.closest("button"))) return;
    event.preventDefault();
    var rect = controlsPanel.getBoundingClientRect();
    var stageRect = stage.getBoundingClientRect();
    var startX = event.clientX, startY = event.clientY;
    var x = rect.left - stageRect.left, y = rect.top - stageRect.top;
    var pointerId = event.pointerId;
    if (controlsHandle.setPointerCapture && pointerId !== undefined) {
      try { controlsHandle.setPointerCapture(pointerId); } catch (error) { /* Optional capture support. */ }
    }
    function move(moveEvent) {
      if (moveEvent.pointerId !== undefined && pointerId !== undefined && moveEvent.pointerId !== pointerId) return;
      var bound = stageBounds();
      controlsPosition.x = Math.max(0, Math.min(bound.width - (controlsPanel.offsetWidth || 320),
        x + moveEvent.clientX - startX));
      controlsPosition.y = Math.max(0, Math.min(bound.height - (controlsPanel.offsetHeight || 260),
        y + moveEvent.clientY - startY));
      controlsPanel.style.left = controlsPosition.x + "px";
      controlsPanel.style.top = controlsPosition.y + "px";
    }
    function stop() {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
      if (controlsHandle.releasePointerCapture && pointerId !== undefined) {
        try { controlsHandle.releasePointerCapture(pointerId); } catch (error) { /* Already released. */ }
      }
    }
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
  }

  function resizeControls(event) {
    if (event.button !== 0) return;
    event.preventDefault();
    var startX = event.clientX, startY = event.clientY;
    var width = controlsPanel.offsetWidth || controlsSize.width;
    var height = controlsPanel.offsetHeight || controlsSize.height;
    var pointerId = event.pointerId;
    function move(moveEvent) {
      if (moveEvent.pointerId !== undefined && pointerId !== undefined && moveEvent.pointerId !== pointerId) return;
      var bounds = stageBounds();
      controlsSize.width = Math.max(270, Math.min(bounds.width - 8, width + moveEvent.clientX - startX));
      controlsSize.height = Math.max(260, Math.min(bounds.height - 8, height + moveEvent.clientY - startY));
      controlsPanel.style.width = controlsSize.width + "px";
      controlsPanel.style.height = controlsSize.height + "px";
    }
    function stop() {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
    }
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
  }

  controlsOpenButton.addEventListener("click", function () {
    setControlsOpen(controlsPanel.hidden);
  });
  controlsClose.addEventListener("click", function () { setControlsOpen(false); });
  controlsHandle.addEventListener("pointerdown", dragControls);
  controlsHandle.addEventListener("keydown", function (event) {
    var dx = { ArrowLeft: -12, ArrowRight: 12 }[event.key] || 0;
    var dy = { ArrowUp: -12, ArrowDown: 12 }[event.key] || 0;
    if (!dx && !dy) return;
    event.preventDefault();
    var bounds = stageBounds();
    controlsPosition.x = Math.max(0, Math.min(bounds.width - controlsPanel.offsetWidth, (controlsPosition.x || 0) + dx));
    controlsPosition.y = Math.max(0, Math.min(bounds.height - controlsPanel.offsetHeight, controlsPosition.y + dy));
    controlsPanel.style.left = controlsPosition.x + "px";
    controlsPanel.style.top = controlsPosition.y + "px";
  });
  futureSlider.addEventListener("input", function () {
    sliderGestureActive = true;
    if (!latestArgs) return;
    var anchor = String(controlContract(latestArgs).anchor_date || "");
    var day = addDays(anchor, Number(futureSlider.value));
    if (day) applyDraftDate(day, false);
  });
  futureSlider.addEventListener("change", function () {
    sliderGestureActive = false;
    if (draftDate) sendProjectionAction("projection", draftDate);
  });
  futureSlider.addEventListener("blur", function () {
    if (sliderGestureActive) {
      sliderGestureActive = false;
      if (draftDate) sendProjectionAction("projection", draftDate);
    }
  });
  futureSlider.addEventListener("pointercancel", function () {
    sliderGestureActive = false;
    if (latestArgs && !pendingActionId) applyDraftDate(latestArgs.selected_date, false);
  });
  futureDateInput.addEventListener("change", function () {
    if (futureDateInput.value) applyDraftDate(futureDateInput.value, true);
  });
  presetTodayButton.addEventListener("click", function () {
    if (latestArgs) applyDraftDate(String(controlContract(latestArgs).anchor_date || ""), true);
  });
  presetThreeYearsButton.addEventListener("click", function () {
    if (!latestArgs) return;
    var day = addCalendarYears(String(controlContract(latestArgs).anchor_date || ""), 3);
    if (day) applyDraftDate(day, true);
  });
  presetTwentyYearsButton.addEventListener("click", function () {
    if (!latestArgs) return;
    var day = addCalendarYears(String(controlContract(latestArgs).anchor_date || ""), 20);
    if (day) applyDraftDate(day, true);
  });
  fitPricesButton.addEventListener("click", function () {
    if (!latestArgs || !window.Plotly || !window.Plotly.relayout) return;
    var axis = chart.layout && chart.layout.xaxis || {};
    var range = Array.isArray(axis.range) && axis.range.length === 2
      ? axis.range : resolveDateRange(chart.data || [], axis, draftDate);
    if (!range) return;
    var fit = fitVisibleLogRange(chart.data, String(range[0]).slice(0, 10),
      String(range[1]).slice(0, 10));
    if (!fit) return;
    var priceAxis = fittedPriceAxis(chart.layout && chart.layout.yaxis, fit);
    // Explicit relayout also resets a user's manual price zoom when uirevision
    // is unchanged, without disturbing their current horizontal viewport.
    window.Plotly.relayout(chart, {
      "yaxis.range": priceAxis.range, "yaxis.autorange": false,
      "yaxis.tickmode": "array", "yaxis.tickvals": priceAxis.tickvals,
      "yaxis.ticktext": priceAxis.ticktext
    });
    if (window.Plotly.restyle && Array.isArray(chart.data)) {
      chart.data.forEach(function (trace, index) {
        if (isSyntheticBuyFloor(trace) && Array.isArray(trace.y)) {
          window.Plotly.restyle(chart, {y: [trace.y.map(function () { return fit.floor; })]}, [index]);
        }
      });
    }
  });
  restoreViewButton.addEventListener("click", function () {
    if (!latestArgs) return;
    var contract = controlContract(latestArgs);
    draftDate = String(contract.default_date || addCalendarYears(contract.anchor_date, 3) || latestArgs.selected_date || "");
    updateFutureControls(latestArgs, draftDate);
    renderPlot(latestArgs, draftDate);
    sendProjectionAction("restore_view");
  });
  futureResizeHandle.addEventListener("pointerdown", resizeControls);
  futureResizeHandle.addEventListener("keydown", function (event) {
    var dx = { ArrowLeft: -18, ArrowRight: 18 }[event.key] || 0;
    var dy = { ArrowUp: -18, ArrowDown: 18 }[event.key] || 0;
    if (!dx && !dy) return;
    event.preventDefault();
    controlsSize.width = Math.max(270, controlsSize.width + dx);
    controlsSize.height = Math.max(260, controlsSize.height + dy);
    controlsPanel.style.width = controlsSize.width + "px";
    controlsPanel.style.height = controlsSize.height + "px";
  });

  dragHandle.addEventListener("pointerdown", startDrag);
  pinButton.addEventListener("click", function () { setPinned(!pinned); });
  returnButton.addEventListener("click", returnToSelected);
  dockButton.addEventListener("click", function () { setFloating(!floating); });
  expandButton.addEventListener("click", function () {
    if (expanded) {
      expanded = false;
      if (savedNormalSize) {
        panel.style.width = savedNormalSize.width + "px";
        panel.style.height = savedNormalSize.height + "px";
      }
      savedNormalSize = null;
    } else {
      var current = currentPanelSize();
      savedNormalSize = { width: current.width, height: current.height };
      expanded = true;
      resizePanel(Math.max(480, current.width), Math.max(560, current.height));
    }
    if (expanded && collapsed) collapsed = false;
    applyVisualState();
  });
  collapseButton.addEventListener("click", function () {
    collapsed = !collapsed;
    if (!collapsed) expanded = false;
    applyVisualState();
  });
  smallerButton.addEventListener("click", function () {
    var size = currentPanelSize();
    resizePanel(size.width - 48, size.height - 42);
  });
  largerButton.addEventListener("click", function () {
    var size = currentPanelSize();
    resizePanel(size.width + 48, size.height + 42);
  });
  resizeHandle.addEventListener("pointerdown", startResize);
  resizeHandle.addEventListener("keydown", function (event) {
    var horizontal = { ArrowLeft: -20, ArrowRight: 20 }[event.key] || 0;
    var vertical = { ArrowUp: -20, ArrowDown: 20 }[event.key] || 0;
    if (!horizontal && !vertical) return;
    event.preventDefault();
    resizePanel(currentPanelSize().width + horizontal, currentPanelSize().height + vertical);
  });

  window.addEventListener("resize", function () {
    hideHoverReadout();
    positionPanel();
    setFrameHeight();
    saveLayout();
  });
  window.addEventListener("message", function (event) {
    var message = event.data;
    if (!message || message.type !== "streamlit:render") return;
    receiveRender(message.args || {});
  });

  if (window.__plotlyLoadFailed) runtimeError.hidden = false;
  post("streamlit:componentReady", { apiVersion: 1 });
  post("streamlit:setFrameHeight", { height: 640 });

  if (typeof ResizeObserver !== "undefined") {
    resizeObserver = new ResizeObserver(function () {
      if (floating) positionPanel();
      setFrameHeight();
    });
    resizeObserver.observe(stage);
  }
})();
