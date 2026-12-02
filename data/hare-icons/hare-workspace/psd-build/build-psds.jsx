/* Build a layered PSD for each icon, and a flattened PNG of each as a check.
   Layers, top to bottom: the guide (hidden), the Hare as a smart object (for brick: the Hare and its outline
   band), the flag's stars, the flag's facets. The three plate/guide layers are copied from their own
   documents in place (an ordinary paste would centre them); the cut-outs are placed as smart objects.
   Afterwards two PSDs are opened again and the contents of their smart objects are opened, to record
   the size of what is embedded.
   Job line (tabs): name   files   x0   y0   side   iw   ih
     files: file=layer name;file=layer name ... top layer first; all one size, iw x ih pixels
     x0, y0, side: the icon's crop box in those files' pixels (it may start outside them)              */
#target photoshop
(function () {
    var base = "Z:\\tmp\\hare-psd\\";
    var log = new File(base + "ps-log-2.txt");
    function note(s) { log.open(log.exists ? "e" : "w"); log.seek(0, 2); log.writeln(s); log.close(); }
    var lines = [], raw = "";
    var job = new File(base + "psd-job.tsv");
    job.open("r"); while (!job.eof) { raw = job.readln(); if (raw) lines.push(raw); } job.close();
    var flag = new File(base + "quit"); flag.open("r"); var quitAfter = flag.readln().replace(/\s/g, "") === "1"; flag.close();
    var wasDialogs = app.displayDialogs, wasUnits = app.preferences.rulerUnits, wasCompat = null;
    try { wasCompat = app.preferences.maximizeCompatibility; app.preferences.maximizeCompatibility = QueryStateType.YES; } catch (e) {}
    app.displayDialogs = DialogModes.NO; app.preferences.rulerUnits = Units.PIXELS;
    var SIDE = 512;

    function copyLayer(doc, file, name, visible) {   // the picture's one layer, copied into doc on top, in place
        var s = app.open(new File(file));
        var layer = s.artLayers[0];
        if (layer.isBackgroundLayer) layer.isBackgroundLayer = false;
        var copy = layer.duplicate(doc, ElementPlacement.PLACEATBEGINNING);
        s.close(SaveOptions.DONOTSAVECHANGES);
        app.activeDocument = doc;
        doc.activeLayer = copy;
        copy.name = name;
        copy.visible = visible;
        return copy;
    }
    function placeHare(doc, file, name, x0, y0, side, iw) {   // the cut-out as a smart object, scaled and put in place
        app.activeDocument = doc;
        var pd = new ActionDescriptor();   // File > Place Embedded: a raw command, as this version has no direct call for it
        pd.putPath(charIDToTypeID("null"), new File(file));
        pd.putEnumerated(charIDToTypeID("FTcs"), charIDToTypeID("QCSt"), charIDToTypeID("Qcsa"));
        var off = new ActionDescriptor();
        off.putUnitDouble(charIDToTypeID("Hrzn"), charIDToTypeID("#Pxl"), 0);
        off.putUnitDouble(charIDToTypeID("Vrtc"), charIDToTypeID("#Pxl"), 0);
        pd.putObject(charIDToTypeID("Ofst"), charIDToTypeID("Ofst"), off);
        app.executeAction(charIDToTypeID("Plc "), pd, DialogModes.NO);
        var so = doc.activeLayer;
        so.name = name;
        var b = so.bounds;
        var now = (b[2].as("px") - b[0].as("px") + 1) / iw;   // the scale it came in at
        var want = SIDE / side;
        so.resize(want / now * 100, want / now * 100, AnchorPosition.TOPLEFT);
        b = so.bounds;
        so.translate(-x0 * want - b[0].as("px"), -y0 * want - b[1].as("px"));
        return so;
    }
    function openSmartObjectContents(path) {   // opens the embedded picture of each smart object, and records its size
        var doc = app.open(new File(path));
        for (var k = 0; k < doc.layers.length; k++) {
            var l = doc.artLayers[k], b = l.bounds;
            var line = "  " + path.replace(/.*\\/, "") + "  \"" + l.name + "\"  " + l.kind + "  visible=" + l.visible +
                       "  at " + b[0].as("px") + "," + b[1].as("px") + "  " + (b[2].as("px") - b[0].as("px") + 1) + "x" + (b[3].as("px") - b[1].as("px") + 1);
            if (l.kind == LayerKind.SMARTOBJECT) {
                app.activeDocument = doc;
                doc.activeLayer = l;
                try {
                    app.runMenuItem(stringIDToTypeID("placedLayerEditContents"));   // Layer > Smart Objects > Edit Contents
                    var inner = app.activeDocument;
                    line += "  -> embedded contents: " + inner.width.as("px") + "x" + inner.height.as("px");
                    inner.close(SaveOptions.DONOTSAVECHANGES);
                    app.activeDocument = doc;
                } catch (e) { line += "  -> could not open the contents (" + e + ")"; }
            }
            note(line);
        }
        doc.close(SaveOptions.DONOTSAVECHANGES);
    }

    note("start: " + app.name + " " + app.version + ", other documents open: " + app.documents.length);
    for (var i = 0; i < lines.length; i++) {
        var p = lines[i].split("\t"), doc = null;
        try {
            var name = p[0], files = p[1].split(";"), x0 = parseFloat(p[2]), y0 = parseFloat(p[3]);
            var side = parseFloat(p[4]), iw = parseFloat(p[5]);
            doc = app.documents.add(SIDE, SIDE, 72, name, NewDocumentMode.RGB, DocumentFill.TRANSPARENT);
            var starter = doc.artLayers[0];   // the empty layer a new document starts with
            copyLayer(doc, base + "layers\\facets-512.png", "Flag: facets", true);
            starter.remove();
            copyLayer(doc, base + "layers\\stars-512.png", "Flag: stars", true);
            for (var k = files.length - 1; k >= 0; k--) {   // bottom layer first, so that the first listed ends on top
                var f = files[k].split("=");
                placeHare(doc, f[0], f[1], x0, y0, side, iw);
            }
            copyLayer(doc, base + "layers\\guide-512.png", "GUIDE: tile edge + lesson dot (hidden; never export)", false);
            var popts = new PhotoshopSaveOptions();
            popts.layers = true;
            popts.embedColorProfile = true;
            doc.saveAs(new File(base + "psd\\" + name + ".psd"), popts, true, Extension.LOWERCASE);
            doc.flatten();
            var gopts = new PNGSaveOptions(); gopts.compression = 6;
            doc.saveAs(new File(base + "check\\" + name + ".png"), gopts, true, Extension.LOWERCASE);
            note("ok " + name);
        } catch (e) { note("ERR " + p[0] + ": " + e + " (line " + e.line + ")"); }
        if (doc !== null) doc.close(SaveOptions.DONOTSAVECHANGES);
    }
    note("--- opening two of them again ---");
    try { openSmartObjectContents(base + "psd\\01-stand.psd"); } catch (e) { note("ERR inspect stand: " + e); }
    try { openSmartObjectContents(base + "psd\\11-brick.psd"); } catch (e) { note("ERR inspect brick: " + e); }
    if (wasCompat !== null) { try { app.preferences.maximizeCompatibility = wasCompat; } catch (e) {} }
    app.displayDialogs = wasDialogs; app.preferences.rulerUnits = wasUnits;
    if (quitAfter && app.documents.length === 0) { note("done; quitting"); app.executeAction(stringIDToTypeID("quit"), undefined, DialogModes.NO); }
    else { note("done; leaving Photoshop open (" + app.documents.length + " document(s) open)"); }
})();
