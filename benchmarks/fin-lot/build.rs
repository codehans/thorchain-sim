use std::{env, fs, path::PathBuf};

fn main() {
    let root = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
    let baseline = root.join("sources/contract.19df5f64.rs");
    let interface = root.join("../../../rujira/packages/rujira-rs/src/interfaces/fin/execute.rs");
    println!("cargo:rerun-if-changed={}", baseline.display());
    println!("cargo:rerun-if-changed={}", interface.display());
    let mut source = fs::read_to_string(&baseline).unwrap();
    if fs::read_to_string(&interface)
        .unwrap()
        .contains("objective: Option<ArbObjective>")
    {
        // Syntax compatibility only: the historical implementation ignores
        // objectives and retains its original first-feasible matching policy.
        source = source
            .replace("ExecuteMsg::Arb { then }", "ExecuteMsg::Arb { then, .. }")
            .replace(
                "ExecuteMsg::Arb { then: None }",
                "ExecuteMsg::Arb { then: None, objective: None }",
            );
    }
    if fs::read_to_string(&interface)
        .unwrap()
        .contains("SettleArb")
    {
        // The frozen caller cannot initiate the new settlement protocol.
        source = source.replace(
            "match msg {\n        ExecuteMsg::Swap(req)",
            "match msg {\n        ExecuteMsg::SettleArb {} => Err(ContractError::Unauthorized {}),\n        ExecuteMsg::Swap(req)",
        );
    }
    let current_interface = fs::read_to_string(&interface).unwrap();
    if current_interface.contains("prepared: Option<u64>") {
        source = source.replace(
            "ExecuteMsg::Arb { then: None, objective: None }",
            "ExecuteMsg::Arb { then: None, objective: None, prepared: None }",
        );
    }
    if current_interface.contains("ScheduleArb") {
        source = source.replace(
            "match msg {\n        ExecuteMsg::SettleArb",
            "match msg {\n        ExecuteMsg::ScheduleArb { .. } => Err(ContractError::Unauthorized {}),\n        ExecuteMsg::SettleArb",
        );
    }
    fs::write(
        PathBuf::from(env::var("OUT_DIR").unwrap()).join("contract_compat.rs"),
        source,
    )
    .unwrap();
}
