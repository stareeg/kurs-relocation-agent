create unique index career_facts_account_fact on career_facts (account_id, id);

create table agent_memory_links (
    account_id bigint not null,
    left_id bigint not null,
    right_id bigint not null,
    primary key (account_id, left_id, right_id),
    check (left_id < right_id),
    foreign key (account_id, left_id) references career_facts(account_id, id) on delete cascade,
    foreign key (account_id, right_id) references career_facts(account_id, id) on delete cascade
);

create index agent_memory_links_right on agent_memory_links(account_id, right_id);
alter table agent_memory_links enable row level security;
create policy agent_memory_links_isolation on agent_memory_links
    using (account_id = current_setting('app.account_id', true)::bigint);
grant select, insert, delete on agent_memory_links to app_rls, app_admin;
