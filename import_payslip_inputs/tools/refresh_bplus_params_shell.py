# re-set bplus.* via ORM so ir.config_parameter cache is invalidated across workers
icp = env['ir.config_parameter'].sudo()
for key in ('bplus.server', 'bplus.database', 'bplus.user', 'bplus.password'):
    val = icp.get_param(key)
    env.cr.execute("SELECT value FROM ir_config_parameter WHERE key=%s", (key,))
    row = env.cr.fetchone()
    db_val = row and row[0]
    if db_val:
        icp.set_param(key, db_val)
    print(key, 'cache_before=', 'SET' if val else 'NONE', 'db=', 'SET' if db_val else 'NONE')
env.registry.clear_cache()
env.cr.commit()
print('=== COMMITTED, caches cleared ===')
