-- Takes the landing page's backend out of a project again. It removes only what is in the rr schema.
-- THIS DELETES ALL FEEDBACK AND VOTES: export rr.feedback first if you want to keep it.
--
-- Before running it, take rr OUT of the project's exposed schemas (Project Settings, Data API).
-- An exposed schema that no longer exists can stop the whole shared project's API from loading.
--
-- Every object is named. There is no cascade, so if anything has been added to rr since, or anything
-- outside rr has come to depend on it, this stops and changes nothing.
begin;

drop function if exists rr.visit(boolean);
drop function if exists rr.list_ideas();
drop function if exists rr.vote(text, uuid);
drop function if exists rr.send_feedback(text, text, text, text, text, text);
drop function if exists rr.ip_hash();

drop table if exists rr.visit_ip;
drop table if exists rr.visits;
drop table if exists rr.votes;
drop table if exists rr.ideas;
drop table if exists rr.feedback;
drop table if exists rr.secret;

drop schema if exists rr;

commit;
