def mine_rate(block, tool, base):
    cfg = block.get('fast_break')
    if cfg and tool.has_tag(*cfg.get('tags', ())):
        return max(1.0, base) / cfg['mine_time']
    return None
