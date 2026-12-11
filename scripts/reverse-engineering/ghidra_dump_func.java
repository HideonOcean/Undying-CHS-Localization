// ghidra_dump_func.java
// Ghidra headless postscript: dump the disassembly of the function containing
// the given address (RVA hex, e.g. 0x102584f0). Uses args as start addresses
// (up to 4). Prints entry point, then every instruction in the function body.
//
// Usage: -postScript ghidra_dump_func.java 0x102584f0 [0x10366d30 ...]

import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.listing.Listing;
import ghidra.program.model.symbol.Symbol;
import ghidra.program.model.symbol.SymbolTable;

import java.util.Iterator;

public class ghidra_dump_func extends GhidraScript {

    public void run() throws Exception {
        String[] args = getScriptArgs();
        StringBuilder sb = new StringBuilder();
        if (args == null || args.length == 0) {
            print("usage: ghidra_dump_func.java <rva-hex> [...]\n");
            return;
        }
        Listing listing = currentProgram.getListing();
        SymbolTable sym = currentProgram.getSymbolTable();
        for (String a : args) {
            String clean = a.replace("0x", "").replace("0X", "");
            long addrVal;
            try {
                addrVal = Long.parseLong(clean, 16);
            } catch (NumberFormatException e) {
                sb.append("bad arg ").append(a).append("\n");
                continue;
            }
            Address addr = currentProgram.getAddressFactory().getDefaultAddressSpace().getAddress(addrVal);
            if (addr == null) { sb.append("null addr ").append(a).append("\n"); continue; }
            Function f = currentProgram.getFunctionManager().getFunctionContaining(addr);
            sb.append("==========================================================\n");
            sb.append("PROGRAM: ").append(currentProgram.getName())
              .append("  target: 0x").append(Long.toHexString(addrVal))
              .append("\n");
            if (f == null) {
                // dump a flat window instead
                sb.append("(no enclosing function) -- dumping 96 instructions from target:\n");
                Iterator<Instruction> flat = listing.getInstructions(addr, true);
                int n = 0;
                while (flat.hasNext() && n < 96) {
                    Instruction ins = flat.next();
                    sb.append(String.format("    0x%08X  %s%n", ins.getAddress().getOffset(), ins.toString()));
                    n++;
                }
                continue;
            }
            sb.append("function: ").append(f.getName())
              .append("  entry: 0x").append(Long.toHexString(f.getEntryPoint().getOffset()))
              .append("  body: 0x").append(Long.toHexString(f.getBody().getMinAddress().getOffset()))
              .append("..0x").append(Long.toHexString(f.getBody().getMaxAddress().getOffset()))
              .append("\n");
            Iterator<Instruction> insIt = listing.getInstructions(f.getEntryPoint(), true);
            while (insIt.hasNext()) {
                Instruction ins = insIt.next();
                if (ins.getAddress().getOffset() > f.getBody().getMaxAddress().getOffset()) break;
                sb.append(String.format("    0x%08X  %s%n", ins.getAddress().getOffset(), ins.toString()));
            }
            sb.append("\n");
        }
        print(sb.toString());
    }
}
