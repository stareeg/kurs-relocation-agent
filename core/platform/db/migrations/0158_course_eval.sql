create table course_eval_runs (
    id bigint generated always as identity primary key,
    account_id bigint not null references accounts(id) on delete cascade,
    title text not null,
    status text not null check (status in ('running', 'completed', 'cancelled', 'failed')),
    report jsonb not null
);

alter table course_eval_runs enable row level security;
create policy course_eval_runs_isolation on course_eval_runs
    using (account_id = current_setting('app.account_id', true)::bigint);
grant select, insert, update, delete on course_eval_runs to app_rls, app_admin;

create index course_eval_runs_history on course_eval_runs (account_id, id desc);
create unique index course_eval_one_active on course_eval_runs ((true)) where status = 'running';

create table course_eval_accounts (
    account_id bigint primary key references accounts(id) on delete cascade,
    eval_id bigint not null references course_eval_runs(id) on delete cascade
);
