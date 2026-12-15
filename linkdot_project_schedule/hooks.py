def post_init_hook(env):
    """Give the existing tasks a WBS order that follows their current order.

    Only ``wbs_sequence`` is initialised, from the native order (sequence, id)
    within each project and parent.  No date is invented: existing tasks stay
    unscheduled.
    """
    env.cr.execute("""
        UPDATE project_task t
           SET wbs_sequence = s.seq
          FROM (SELECT id, 10 * ROW_NUMBER() OVER (
                       PARTITION BY project_id, parent_id ORDER BY sequence, id) AS seq
                  FROM project_task
                 WHERE project_id IS NOT NULL) s
         WHERE s.id = t.id
    """)
    env['project.task'].invalidate_model(['wbs_sequence'])
