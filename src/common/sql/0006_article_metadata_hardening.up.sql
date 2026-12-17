create or replace function canonicalize_article_site_name()
returns trigger
language plpgsql
as $$
declare
  canonical_site_name text;
  current_site_name text;
begin
  canonical_site_name := regexp_replace(lower(coalesce(new.site_domain, '')), '^www\.', '');
  current_site_name := coalesce(new.site_name, '');

  if canonical_site_name <> '' and current_site_name <> canonical_site_name then
    if current_site_name <> '' then
      new.metadata_json := jsonb_set(
        coalesce(new.metadata_json, '{}'::jsonb),
        '{site_name_raw}',
        coalesce(
          coalesce(new.metadata_json, '{}'::jsonb) -> 'site_name_raw',
          to_jsonb(current_site_name)
        ),
        true
      );
    else
      new.metadata_json := coalesce(new.metadata_json, '{}'::jsonb);
    end if;
    new.site_name := canonical_site_name;
  elsif new.metadata_json is null then
    new.metadata_json := '{}'::jsonb;
  end if;

  return new;
end;
$$;

drop trigger if exists trg_extracted_articles_canonicalize_site_name on extracted_articles;
create trigger trg_extracted_articles_canonicalize_site_name
before insert or update on extracted_articles
for each row
execute function canonicalize_article_site_name();

drop trigger if exists trg_normalized_articles_canonicalize_site_name on normalized_articles;
create trigger trg_normalized_articles_canonicalize_site_name
before insert or update on normalized_articles
for each row
execute function canonicalize_article_site_name();

create or replace function sync_backfill_candidate_from_extracted_article()
returns trigger
language plpgsql
as $$
begin
  update historical_backfill_candidates
  set raw_document_id = coalesce(raw_document_id, new.raw_document_id),
      published_at = coalesce(published_at, new.published_at),
      published_at_raw = case
        when published_at_raw = '' then coalesce(new.published_at_raw, '')
        else published_at_raw
      end,
      updated_at = now()
  where source_id = new.source_id
    and canonical_url = new.canonical_url
    and (
      raw_document_id is null
      or published_at is null
      or published_at_raw = ''
    );

  return null;
end;
$$;

drop trigger if exists trg_extracted_articles_sync_backfill_candidate on extracted_articles;
create trigger trg_extracted_articles_sync_backfill_candidate
after insert or update of raw_document_id, canonical_url, published_at, published_at_raw
on extracted_articles
for each row
execute function sync_backfill_candidate_from_extracted_article();
