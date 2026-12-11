// ghidra_list_ops.java - list functions named operator<< and disassemble FUN_1037a190's calls
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.*;
import ghidra.program.model.address.Address;
import java.util.*;

public class ghidra_list_ops extends GhidraScript {
    public void run() throws Exception {
        Listing listing = currentProgram.getListing();
        FunctionManager fm = currentProgram.getFunctionManager();
        StringBuilder sb = new StringBuilder();
        // find operator<< functions
        for (Function f : fm.getFunctions(true)) {
            String n = f.getName();
            if (n.contains("operator<<") || n.toLowerCase().contains("compact")) {
                sb.append("op ").append(n).append(" @0x").append(Long.toHexString(f.getEntryPoint().getOffset())).append("\n");
            }
        }
        // disassemble FUN_1037a190
        Address a = currentProgram.getAddressFactory().getDefaultAddressSpace().getAddress(0x1037a190L);
        Function f = fm.getFunctionAt(a);
        if (f == null) f = fm.getFunctionContaining(a);
        sb.append("\n=== FUN_1037a190 disasm ===\n");
        InstructionIterator it = listing.getInstructions(f.getBody(), true);
        while (it.hasNext()) {
            Instruction ins = it.next();
            sb.append(ins.getAddress()).append(" ").append(ins.toString()).append("\n");
        }
        print(sb.toString());
    }
}
