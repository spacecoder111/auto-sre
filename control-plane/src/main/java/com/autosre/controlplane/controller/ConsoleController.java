package com.autosre.controlplane.controller;

import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import com.autosre.controlplane.exception.IncidentNotFoundException;

@RestController
@RequestMapping("/api/v1/console")
public class ConsoleController {
  private final JdbcTemplate db;

  public ConsoleController(JdbcTemplate db) {
    this.db = db;
  }

  // Keep stack traces, source and subprocess logs out of the polling path.
  @GetMapping
  public List<Map<String,Object>> recent() {
    return db.queryForList("""
        select i.id, i.exception_type as error, i.status, i.resolution_time_ms as ms,
               coalesce(i.pr_url like 'file://%' or i.pr_url like 'local://%', false) as local_fix,
               i.branch, i.created_at as created, i.deduplicated_hits as duplicates, i.total_tokens_used as tokens,
               coalesce(p.attempt_number,0) as attempts,
               coalesce(split_part(split_part(p.generated_patch_diff, '--- a/', 2), chr(10), 1), '') as file
          from incidents i
          left join lateral (
            select attempt_number, generated_patch_diff from agent_runs
             where incident_id=i.id and step_name='PATCH' and i.status <> 'PENDING'
               and created_at >= coalesce((select max(r.created_at) from agent_runs r
                    where r.incident_id=i.id and r.step_name='LOCATE'), i.created_at)
             order by created_at desc, attempt_number desc limit 1
          ) p on true
         order by i.created_at desc, i.id limit 100
        """);
  }

  @GetMapping("/{id}")
  public Map<String,Object> detail(@PathVariable UUID id) {
    var rows = db.queryForList("""
        select i.status, i.resolution_time_ms as ms, i.pr_url, coalesce(p.generated_patch_diff,'') || chr(10) ||
               coalesce(p.generated_test_diff,'') as diff
          from incidents i left join lateral (
            select generated_patch_diff, generated_test_diff from agent_runs
             where incident_id=i.id and step_name='PATCH' and i.status <> 'PENDING'
               and created_at >= coalesce((select max(r.created_at) from agent_runs r
                    where r.incident_id=i.id and r.step_name='LOCATE'), i.created_at)
             order by created_at desc, attempt_number desc limit 1
          ) p on true where i.id=?
        """, id);
    if (rows.isEmpty()) throw new IncidentNotFoundException(id);
    var result = rows.getFirst();
    result.put("steps", db.queryForList("""
        select step_name, attempt_number, passed, duration_ms from agent_runs
         where incident_id=? order by created_at
        """,id));
    return result;
  }
}
