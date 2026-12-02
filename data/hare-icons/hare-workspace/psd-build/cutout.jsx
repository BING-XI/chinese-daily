/* Cut the Hare out of each listed picture: the background is cleared to transparency (Select > Subject,
   inverted), the dark lines optionally thickened by a pixel first.
   Sources are only read; results go to the output path on each job line.
   Expects cut-job.tsv and a quit file (0 or 1) beside this script, and writes ps-log-cut.txt there.
   Job line: source <TAB> minimum-radius (0 = none) <TAB> grow <TAB> output   (tabs, Windows paths)         */
#target photoshop
(function () {
    var base = "Z:\\tmp\\hare-psd\\";
    var log = new File(base + "ps-log-cut.txt");
    function note(s) { log.open(log.exists ? "e" : "w"); log.seek(0, 2); log.writeln(s); log.close(); }
    var lines = [], raw = "";
    var job = new File(base + "cut-job.tsv");
    job.open("r"); while (!job.eof) { raw = job.readln(); if (raw) lines.push(raw); } job.close();
    var flag = new File(base + "quit"); flag.open("r"); var quitAfter = flag.readln().replace(/\s/g, "") === "1"; flag.close();
    var wasDialogs = app.displayDialogs, wasUnits = app.preferences.rulerUnits;
    app.displayDialogs = DialogModes.NO; app.preferences.rulerUnits = Units.PIXELS;
    note("start: " + app.name + " " + app.version + ", other documents open: " + app.documents.length);
    for (var i = 0; i < lines.length; i++) {
        var p = lines[i].split("\t"), doc = null;
        try {
            doc = app.open(new File(p[0]));
            if (doc.mode != DocumentMode.RGB) doc.changeMode(ChangeMode.RGB);            // e.g. an indexed-colour GIF
            if (doc.bitsPerChannel != BitsPerChannelType.EIGHT) doc.bitsPerChannel = BitsPerChannelType.EIGHT;
            var picture = doc.activeLayer;
            picture.isBackgroundLayer = false;
            if (parseInt(p[1], 10) > 0) picture.applyMinimum(parseInt(p[1], 10));        // thicker dark lines
            var d = new ActionDescriptor();
            d.putBoolean(stringIDToTypeID("sampleAllLayers"), false);
            app.executeAction(stringIDToTypeID("autoCutout"), d, DialogModes.NO);        // Select > Subject
            doc.selection.invert();                                                     // so that the background is selected
            if (parseInt(p[2], 10) > 0) doc.selection.expand(parseInt(p[2], 10));        // takes in the pale fringe
            doc.selection.clear();                                                      // background -> transparent
            doc.selection.deselect();
            var opts = new PNGSaveOptions(); opts.compression = 6;
            doc.saveAs(new File(p[3]), opts, true, Extension.LOWERCASE);
            note("ok " + p[3] + " " + doc.width.as("px") + "x" + doc.height.as("px"));
        } catch (e) { note("ERR " + p[3] + ": " + e + " (line " + e.line + ")"); }
        if (doc !== null) doc.close(SaveOptions.DONOTSAVECHANGES);
    }
    app.displayDialogs = wasDialogs; app.preferences.rulerUnits = wasUnits;
    if (quitAfter && app.documents.length === 0) { note("done; quitting"); app.executeAction(stringIDToTypeID("quit"), undefined, DialogModes.NO); }
    else { note("done; leaving Photoshop open (" + app.documents.length + " document(s) open)"); }
})();
