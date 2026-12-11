// ghidra_find_strings.java
// Ghidra headless postscript: find defined string literals matching a name list,
// print their addresses and every reference TO them (with the enclosing function's
// disassembly). Used to locate native text-draw/measure functions in the engine
// (e.g. "execDrawText", "execTextSize", "UFont") by their registration strings.
//
// Usage:  -postScript ghidra_find_strings.java [name ...]
// Without args a default set is used. Names match case-insensitively as substrings.

import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Data;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;

import java.util.*;

public class ghidra_find_strings extends GhidraScript {

    private StringBuilder sb = new StringBuilder();

    private void out(String s) { sb.append(s).append("\n"); }

    private static final String[] DEFAULT_NAMES = {
        "execDrawText", "execTextSize", "execStrLen", "DrawText", "TextSize",
        "UFont", "Font", "GetCharExtent", "TextExtent", "Glyph", "GetCharWidth",
        "DrawTextClipped", "StrLen", "DrawTile", "CreateFont", "Char",
        "FontFactory", "ScanFontBox", "FactoryCreateBinary", "FactoryCreateNew",
        "CharacterMap"
    };

    private String[] names;
    private Set<Function> printed = new HashSet<Function>();

    public void run() throws Exception {
        if (getScriptArgs() != null && getScriptArgs().length > 0) {
            names = getScriptArgs();
        } else {
            names = DEFAULT_NAMES;
        }
        String[] lower = new String[names.length];
        for (int i = 0; i < names.length; i++) lower[i] = names[i].toLowerCase();

        out("======================================================================");
        out("PROGRAM: " + currentProgram.getName());
        out("LOOKING FOR: " + java.util.Arrays.toString(names));
        out("======================================================================");

        // gather all defined string data
        List<Data> strings = new ArrayList<Data>();
        for (Iterator<Data> it = currentProgram.getListing().getDefinedData(true); it.hasNext(); ) {
            Data d = it.next();
            if (d.hasStringValue()) strings.add(d);
        }
        out("defined string data: " + strings.size());

        for (int i = 0; i < strings.size(); i++) {
            Data d = strings.get(i);
            String v = d.getDefaultValueRepresentation();
            if (v == null) continue;
            String vLower = v.toLowerCase();
            String hit = null;
            for (int k = 0; k < lower.length; k++) {
                if (vLower.contains(lower[k])) { hit = names[k]; break; }
            }
            if (hit == null) continue;
            Address a = d.getMinAddress();
            out("");
            out("### string \"" + v + "\"  @ 0x" + Long.toHexString(a.getOffset())
                + "  [matched: " + hit + "]");
            ReferenceIterator rit = currentProgram.getReferenceManager().getReferencesTo(a);
            int refs = 0;
            while (rit.hasNext()) {
                Reference r = rit.next();
                refs++;
                Function frm = currentProgram.getFunctionManager().getFunctionContaining(r.getFromAddress());
                out("    <- 0x" + Long.toHexString(r.getFromAddress().getOffset())
                    + "  [" + (r.getReferenceType().isCall() ? "CALL" : r.getReferenceType().toString()) + "]  "
                    + (frm == null ? "(no enclosing function)" : frm.getName() + " @ 0x" + Long.toHexString(frm.getEntryPoint().getOffset())));
                if (frm != null && !printed.contains(frm)) {
                    printed.add(frm);
                    out("    --- disassembly of " + frm.getName() + " @ 0x"
                        + Long.toHexString(frm.getEntryPoint().getOffset()) + " ---");
                    Iterator<Instruction> insIt = currentProgram.getListing().getInstructions(frm.getEntryPoint(), true);
                    while (insIt.hasNext()) {
                        Instruction ins = insIt.next();
                        if (ins.getAddress().getOffset() > frm.getBody().getMaxAddress().getOffset()) break;
                        out("        " + ins.toString());
                    }
                }
            }
            if (refs == 0) out("    (no references)");
        }

        out("");
        out("[END] " + currentProgram.getName());
        print(sb.toString());
    }
}
