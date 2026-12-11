# LangGraph interrupt() 封装
from langgraph.graph import StateGraph
from langgraph.types import Command

async def get_interrupt_into(graph_instance: StateGraph, config:dict):
    """获取当前图挂起的审批信息。如果没有挂起，返回 None。"""
    snapshot = await graph_instance.aget_state(config)
        
        # 检查是否被 interrupt 挂起
    if snapshot.next and snapshot.tasks:
        return snapshot.tasks[0].interrupts[0].value
    
    return None

async def resume_graph(graph_instance:StateGraph, decision:str, config:dict):
    """唤醒图执行，并返回执行结果。"""

    return await graph_instance.ainvoke(
        Command(resume=decision),
        config = config)