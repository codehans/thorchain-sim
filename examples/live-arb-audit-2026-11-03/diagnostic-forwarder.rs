use cosmwasm_std::{entry_point, Binary, CosmosMsg, Deps, DepsMut, Env, MessageInfo, Response, StdError, StdResult};
use serde::Deserialize;
#[derive(Deserialize)]
#[serde(rename_all="snake_case")]
pub enum ExecuteMsg { ReflectMsg { msgs: Vec<CosmosMsg> } }
#[entry_point]
pub fn instantiate(_: DepsMut, _: Env, _: MessageInfo, _: serde::de::IgnoredAny) -> StdResult<Response> { Ok(Response::new()) }
#[entry_point]
pub fn execute(_: DepsMut, env: Env, info: MessageInfo, msg: ExecuteMsg) -> StdResult<Response> {
    if env.transaction.is_some() || info.sender.as_str() != "thor15q46zcln5qkmyt7azje3qyvlrfxzl8j2v9k6rw" { return Err(StdError::generic_err("diagnostic requires native EndBlock scheduler")); }
    let ExecuteMsg::ReflectMsg { msgs } = msg;
    if msgs.len() != 2 { return Err(StdError::generic_err("diagnostic requires two messages")); }
    Ok(Response::new().add_messages(msgs))
}
#[entry_point]
pub fn query(_: Deps, _: Env, _: serde::de::IgnoredAny) -> StdResult<Binary> { Err(StdError::generic_err("diagnostic has no quote implementation")) }
