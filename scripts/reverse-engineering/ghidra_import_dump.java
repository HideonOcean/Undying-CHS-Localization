// ghidra_import_dump.java
// Ghidra headless postscript: dump imported APIs and locate callers of
// text-rendering / codepage APIs (the DBCS-Unicode text-pipeline patch surface).
//
// Run (Ghidra install root):
//   support\analyzeHeadless.bat <projDir> <projName> -import x.dll \
//       -postScript ghidra_import_dump.java [targetName ...]
//
// Optional args: target API names to focus on. Without args a default text/render set
// is used. Output is written via print() -> headless stdout.
//
// Ghidra 12 notes: scripts must be a REAL class; the program managers are reached via
// currentProgram.getMemory()/getListing()/getFunctionManager()/getReferenceManager().

//@source https://ghidra.re/docs/  // Ghidra scripting API
//@category Analysis
//@description Dump imports and callers of text-rendering APIs

import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.mem.Memory;
import ghidra.program.model.mem.MemoryBlock;
import ghidra.program.model.symbol.Namespace;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;
import ghidra.program.model.symbol.Symbol;

import java.util.*;

public class ghidra_import_dump extends GhidraScript {

    private StringBuilder sb = new StringBuilder();

    private void out(String s) { sb.append(s).append("\n"); }

    private static final String[] DEFAULT_TARGETS = {
        "DrawTextA", "DrawTextW", "DrawText", "DrawTextExA",
        "TextOutA", "TextOutW",
        "GetTextExtentPoint32A", "GetTextExtentPoint32W", "GetTextExtentPointA",
        "CreateFontA", "CreateFontIndirectA", "CreateFontIndirectExA",
        "SelectObject", "SetTextColor", "SetBkMode", "SetBkColor", "GetStockObject",
        "GetDC", "GetDCEx", "ReleaseDC", "BeginPaint", "EndPaint",
        "BitBlt", "StretchBlt", "CreateCompatibleDC", "CreateDIBSection",
        "GetCharABCWidthsA", "GetTextMetricsA", "GetStringTypeExA", "EnumFontFamiliesA",
        "AddFontResourceA", "AddFontMemResourceEx", "MapLanguageID",
        "MultiByteToWideChar", "WideCharToMultiByte", "IsDBCSLeadByte", "IsDBCSLeadByteEx",
        "IsDBCSLeadEx", "GetCPInfo", "GetOEMCP", "GetACP", "SetCP",
        "lstrlenA", "lstrlenW", "lstrcmpiA", "StrCmpINW", "Strnicmp"
    };

    public void run() throws Exception {
        out("======================================================================");
        out("PROGRAM: " + currentProgram.getName());
        try {
            out("IMAGEBASE: 0x" + Long.toHexString(currentProgram.getImageBase().getOffset()));
        } catch (Exception e) { }
        out("MEMORY:");
        MemoryBlock[] blocks = currentProgram.getMemory().getBlocks();
        for (int i = 0; i < blocks.length; i++) {
            MemoryBlock b = blocks[i];
            out(String.format("    %-14s %08X-%08X  attrs=%s",
                b.getName(),
                b.getStart().getOffset(),
                b.getEnd().getOffset(),
                "" + b.isRead() + b.isWrite() + b.isExecute()));
        }

        // ---------------------------------------------------------------- imports
        out("");
        out("======================================================================");
        out("[IMPORTS] imported / external functions");
        out("======================================================================");
        Map<String, List<String>> byMod = new TreeMap<String, List<String>>();
        Iterator<Function> fi = currentProgram.getFunctionManager().getFunctions(true);
        Iterator<Function> fx = currentProgram.getFunctionManager().getExternalFunctions();
        List<Function> allF = new ArrayList<Function>();
        while (fi.hasNext()) allF.add(fi.next());
        while (fx.hasNext()) allF.add(fx.next());
        for (Function f : allF) {
            if (!f.isExternal()) continue;
            Symbol sym = f.getSymbol();
            if (sym == null) continue;
            String mod = "?";
            Namespace ns = sym.getParentNamespace();
            if (ns != null && !ns.isGlobal()) mod = ns.getName();
            String name = sym.getName();
            List<String> list = byMod.get(mod);
            if (list == null) { list = new ArrayList<String>(); byMod.put(mod, list); }
            list.add(name);
        }
        for (Map.Entry<String, List<String>> ent : byMod.entrySet()) {
            out("");
            out("--- module: " + ent.getKey() + " ---");
            List<String> names = ent.getValue();
            Collections.sort(names);
            for (String n : names) out("    " + n);
        }

        // ---------------------------------------------------------------- targets
        String[] targets;
        if (getScriptArgs() != null && getScriptArgs().length > 0) {
            targets = getScriptArgs();
        } else {
            targets = DEFAULT_TARGETS;
        }
        Set<String> want = new TreeSet<String>();
        for (String t : targets) want.add(t);

        out("");
        out("======================================================================");
        out("[TARGET RESOLUTION]  requested: " + want);
        out("======================================================================");
        Map<String, List<Function>> found = new TreeMap<String, List<Function>>();
        for (Function f : allF) {
            if (want.contains(f.getName())) {
                List<Function> l = found.get(f.getName());
                if (l == null) { l = new ArrayList<Function>(); found.put(f.getName(), l); }
                l.add(f);
            }
        }
        for (Map.Entry<String, List<Function>> ent : found.entrySet()) {
            for (Function f : ent.getValue()) {
                out("    MATCH 0x" + Long.toHexString(f.getEntryPoint().getOffset()) + "  " + f.getName());
            }
        }
        Set<String> missing = new TreeSet<String>(want);
        missing.removeAll(found.keySet());
        if (!missing.isEmpty()) out("    NOT FOUND: " + missing);

        // ---------------------------------------------------------------- callers
        out("");
        out("======================================================================");
        out("[CALLERS] call sites + disassembly of enclosing function");
        out("======================================================================");
        for (String tname : new TreeSet<String>(found.keySet())) {
            for (Function tf : found.get(tname)) {
                Address ta = tf.getEntryPoint();
                out("");
                out("### target " + tf.getName() + " @ 0x" + Long.toHexString(ta.getOffset())
                    + (tf.isExternal() ? "  [EXTERNAL IMPORT]" : "  [INTERNAL]"));
                List<Reference> refs = new ArrayList<Reference>();
                ReferenceIterator rit = currentProgram.getReferenceManager().getReferencesTo(ta);
                while (rit.hasNext()) refs.add(rit.next());
                out("    inbound refs: " + refs.size());
                Set<Function> callers = new TreeSet<Function>(
                    new Comparator<Function>() {
                        public int compare(Function a, Function b) {
                            return Long.compare(a.getEntryPoint().getOffset(),
                                                b.getEntryPoint().getOffset());
                        }
                    });
                for (Reference r : refs) {
                    Function frm = currentProgram.getFunctionManager().getFunctionContaining(r.getFromAddress());
                    String tag = r.getReferenceType().isCall() ? "CALL" : r.getReferenceType().toString();
                    out("    <- 0x" + Long.toHexString(r.getFromAddress().getOffset())
                        + "  [" + tag + "]  "
                        + (frm == null ? "(no enclosing function)"
                                       : frm.getName() + " @ 0x" + Long.toHexString(frm.getEntryPoint().getOffset())));
                    if (frm != null) callers.add(frm);
                }
                for (Function frm : callers) {
                    out("    --- disassembly of " + frm.getName() + " @ 0x"
                        + Long.toHexString(frm.getEntryPoint().getOffset()) + " ---");
                    Iterator<Instruction> it = currentProgram.getListing().getInstructions(frm.getEntryPoint(), true);
                    while (it.hasNext()) {
                        Instruction ins = it.next();
                        if (ins.getAddress().getOffset() > frm.getBody().getMaxAddress().getOffset()) break;
                        out("        " + ins.toString());
                    }
                }
                if (callers.isEmpty()) out("    (no internal callers; referenced as data only or unused)");
            }
        }

        // ---------------------------------------------------------------- refs
        out("");
        out("======================================================================");
        out("[REFS] every reference into each target");
        out("======================================================================");
        for (String tname : new TreeSet<String>(found.keySet())) {
            for (Function tf : found.get(tname)) {
                Address ta = tf.getEntryPoint();
                ReferenceIterator rit = currentProgram.getReferenceManager().getReferencesTo(ta);
                while (rit.hasNext()) {
                    Reference ref = rit.next();
                    out(String.format("    0x%08X  <-  0x%08X  (%s)",
                        ta.getOffset(), ref.getFromAddress().getOffset(), ref.getReferenceType()));
                }
            }
        }

        out("");
        out("[END] " + currentProgram.getName());

        print(sb.toString());
    }
}
