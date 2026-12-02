/* Split the brick Hare into two transparent pictures of the same size: the rabbit alone, and its black
   outline band alone. Each is saved from a document with a single layer and no extra channel (a PNG save
   needs that here). The source is only read; results go to out\ in this folder.                      */
#target photoshop
(function () {
    var base = "Z:\\tmp\\hare-psd\\";
    var log = new File(base + "ps-log-1.txt");
    function note(s) { log.open(log.exists ? "e" : "w"); log.seek(0, 2); log.writeln(s); log.close(); }
    var flag = new File(base + "quit"); flag.open("r"); var quitAfter = flag.readln().replace(/\s/g, "") === "1"; flag.close();
    var job = new File(base + "brick-job.txt"); job.open("r"); var src = job.readln(); job.close();
    var wasDialogs = app.displayDialogs, wasUnits = app.preferences.rulerUnits;
    app.displayDialogs = DialogModes.NO; app.preferences.rulerUnits = Units.PIXELS;
    var black = new SolidColor(); black.rgb.red = 22; black.rgb.green = 18; black.rgb.blue = 18;
    var opts = new PNGSaveOptions(); opts.compression = 6;
    var doc = null, copy = null;
    try {
        doc = app.open(new File(src));
        var picture = doc.activeLayer;
        picture.isBackgroundLayer = false;
        var d = new ActionDescriptor();
        d.putBoolean(stringIDToTypeID("sampleAllLayers"), false);
        app.executeAction(stringIDToTypeID("autoCutout"), d, DialogModes.NO);   // Select > Subject
        var shape = doc.channels.add();
        doc.selection.store(shape);
        doc.activeChannels = doc.componentChannels;
        // the band: just outside the subject, on a layer under the picture
        var outline = doc.artLayers.add();
        doc.activeLayer = outline;
        outline.move(picture, ElementPlacement.PLACEAFTER);
        doc.selection.load(shape, SelectionType.REPLACE);
        doc.selection.expand(12);
        doc.selection.feather(1.5);
        doc.selection.load(shape, SelectionType.DIMINISH);
        doc.selection.fill(black, ColorBlendMode.NORMAL, 100, false);
        doc.selection.deselect();
        // the rabbit alone, in a copy of the document
        copy = doc.duplicate();
        copy.artLayers.getByName(outline.name).remove();
        app.activeDocument = copy;
        var shape2 = copy.channels.getByName(shape.name);
        copy.selection.load(shape2, SelectionType.REPLACE);
        copy.selection.invert();
        copy.selection.clear();                                  // background -> transparent
        copy.selection.deselect();
        shape2.remove();
        copy.activeLayer = copy.artLayers[0];
        copy.saveAs(new File(base + "out\\brick-rabbit-cream.png"), opts, true, Extension.LOWERCASE);
        copy.close(SaveOptions.DONOTSAVECHANGES);
        copy = null;
        note("ok rabbit alone");
        // the band alone, in the original
        app.activeDocument = doc;
        picture.remove();
        shape.remove();
        doc.activeLayer = outline;
        doc.saveAs(new File(base + "out\\brick-band.png"), opts, true, Extension.LOWERCASE);
        note("ok outline band alone");
    } catch (e) { note("ERR " + e + " (line " + e.line + ")"); }
    if (doc !== null) doc.close(SaveOptions.DONOTSAVECHANGES);
    if (copy !== null) copy.close(SaveOptions.DONOTSAVECHANGES);
    app.displayDialogs = wasDialogs; app.preferences.rulerUnits = wasUnits;
    if (quitAfter && app.documents.length === 0) { note("done; quitting"); app.executeAction(stringIDToTypeID("quit"), undefined, DialogModes.NO); }
    else { note("done; leaving Photoshop open (" + app.documents.length + " document(s) open)"); }
})();
