-- 한포로그 Supabase 초기 설정 SQL
-- Supabase 대시보드 > SQL Editor > New query 에 전체를 붙여넣고 Run 하세요.

-- 1) 프로필 (닉네임, 지역, 개인정보 동의 시각)
create table if not exists public.profiles (
  user_id     uuid primary key references auth.users(id) on delete cascade default auth.uid(),
  nickname    text,
  region      text default '서울',
  consent_at  timestamptz default now(),
  created_at  timestamptz default now()
);

-- 2) 일별 증상 기록 (사용자당 하루 1행)
create table if not exists public.records (
  id            bigint generated always as identity primary key,
  user_id       uuid not null references auth.users(id) on delete cascade default auth.uid(),
  record_date   date not null,
  itch          smallint check (itch between 1 and 5),
  bleeding      boolean default false,
  blisters      boolean default false,
  oozing        boolean default false,
  cracking      boolean default false,
  change        smallint check (change between -1 and 1),
  sleep_hours   numeric(3,1),
  stress        smallint check (stress between 1 and 5),
  products      text,
  memo          text,
  temp_mean     numeric,
  temp_max      numeric,
  temp_min      numeric,
  humidity      numeric,
  precipitation numeric,
  created_at    timestamptz default now(),
  updated_at    timestamptz default now(),
  unique (user_id, record_date)
);

-- 3) 사진 메타데이터 (실제 파일은 Storage의 photos 버킷)
create table if not exists public.photos (
  id           bigint generated always as identity primary key,
  user_id      uuid not null references auth.users(id) on delete cascade default auth.uid(),
  record_date  date not null,
  part         text not null check (part in ('hand', 'foot', 'other')),
  path         text not null unique,
  created_at   timestamptz default now()
);
create index if not exists photos_user_date on public.photos (user_id, record_date);

-- 4) 관심 제품
create table if not exists public.wishlist (
  id          bigint generated always as identity primary key,
  user_id     uuid not null references auth.users(id) on delete cascade default auth.uid(),
  title       text not null,
  price       integer,
  mall        text,
  link        text not null,
  image       text,
  created_at  timestamptz default now(),
  unique (user_id, link)
);

-- 5) 행 수준 보안(RLS): 로그인한 본인 데이터만 읽고 쓸 수 있음
alter table public.profiles enable row level security;
alter table public.records  enable row level security;
alter table public.photos   enable row level security;
alter table public.wishlist enable row level security;

drop policy if exists "own profile"  on public.profiles;
drop policy if exists "own records"  on public.records;
drop policy if exists "own photos"   on public.photos;
drop policy if exists "own wishlist" on public.wishlist;

create policy "own profile"  on public.profiles for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own records"  on public.records  for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own photos"   on public.photos   for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
create policy "own wishlist" on public.wishlist for all to authenticated
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

grant select, insert, update, delete on public.profiles, public.records, public.photos, public.wishlist to authenticated;
grant usage, select on all sequences in schema public to authenticated;

-- 6) 사진 저장소: 비공개 버킷, 경로가 "본인ID/..." 인 파일만 접근 가능
insert into storage.buckets (id, name, public)
values ('photos', 'photos', false)
on conflict (id) do nothing;

drop policy if exists "photos select own" on storage.objects;
drop policy if exists "photos insert own" on storage.objects;
drop policy if exists "photos update own" on storage.objects;
drop policy if exists "photos delete own" on storage.objects;

create policy "photos select own" on storage.objects for select to authenticated
  using (bucket_id = 'photos' and (storage.foldername(name))[1] = auth.uid()::text);
create policy "photos insert own" on storage.objects for insert to authenticated
  with check (bucket_id = 'photos' and (storage.foldername(name))[1] = auth.uid()::text);
create policy "photos update own" on storage.objects for update to authenticated
  using (bucket_id = 'photos' and (storage.foldername(name))[1] = auth.uid()::text);
create policy "photos delete own" on storage.objects for delete to authenticated
  using (bucket_id = 'photos' and (storage.foldername(name))[1] = auth.uid()::text);
