// ghidra_list_refs.java
// Compact: find defined strings matching name args, print their addresses and
// the (name, address) of every referencing function. No disassembly.
// Usage: -postScript ghidra_list_refs.java UFont CharacterMap FFontPage
//        -ScriptArgs [names...]  (with -NoTargets to skip default target list)

import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Data;
import ghidra.program.model.listing.Function;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.ReferenceIterator;

import java.util.*;

public class ghidra_list_refs extends GhidraScript {

    private StringBuilder sb = new StringBuilder();
    private void out(String s) { sb.append(s).append("\n"); }

    private static final String[] DEFAULT_NAMES = {
        "UFont", "FFontPage", "FFontCharacter", "CharacterMap", "CharactersPerPage",
        "ScanFontBox", "ImportFont", "FactoryCreateBinary"
    };

    public void run() throws Exception {
        String[] args = getScriptArgs();
        String[] names = (args != null && args.length > 0) ? args : DEFAULT_NAMES;
        String[] lower = new String[names.length];
        for (int i = 0; i < names.length; i++) lower[i] = names[i].toLowerCase();

        out("======================================================================");
        out("PROGRAM: " + currentProgram.getName());
        out("LOOKING FOR: " + Arrays.toString(names));
        out("======================================================================");

        List<Data> strings = new ArrayList<Data>();
        for (Iterator<Data> it = currentProgram.getListing().getDefinedData(true); it.hasNext(); ) {
            Data d = it.next();
            if (d.hasStringValue()) strings.add(d);
        }
        out("defined string data: " + strings.size());

        for (Data d : strings) {
            String v = d.getDefaultValueRepresentation();
            if (v == null) continue;
            String vl = v.toLowerCase();
            boolean hit = false;
            for (String s : lower) if (vl.contains(s)) { hit = true; break; }
            if (!hit) continue;
            Address a = d.getMinAddress();
            out("");
            out("### \"" + v + "\" @ 0x" + Long.toHexString(a.getOffset()));
            ReferenceIterator rit = currentProgram.getReferenceManager().getReferencesTo(a);
            boolean any = false;
            while (rit.hasNext()) {
                Reference r = rit.next();
                any = true;
                Function f = currentProgram.getFunctionManager().getFunctionContaining(r.getFromAddress());
                out("    <- 0x" + Long.toHexString(r.getFromAddress().getOffset())
                    + (f == null ? "  (no fn)" : "  " + f.getName() + " @ 0x" + Long.toHexString(f.getEntryPoint().getOffset())));
            }
            if (!any) out("    (no references)");
        }
        out("");
        out("[END] " + currentProgram.getName());
        print(sb.toString());
    }
}
