create table course_eval_datasets (
    account_id bigint not null references accounts(id) on delete cascade,
    version text not null check (version ~ '^[a-f0-9]{64}$'),
    filename text not null,
    extension text not null check(extension in ('yaml', 'yml', 'json')),
    source bytea not null check(octet_length(source) between 1 and 131072),
    scenarios jsonb not null,
    uploaded_at timestamptz not null default now(),
    primary key (account_id, version)
);

alter table course_eval_datasets enable row level security;
create policy course_eval_datasets_isolation on course_eval_datasets
    using (account_id = current_setting('app.account_id', true)::bigint);
grant select, insert on course_eval_datasets to app_rls, app_admin;
