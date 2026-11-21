-- Applied by Luna 2026-10-23 (Nik approved insert-between): allow sub-ids time_point_NNNN_KK for after_time_point inserts.
alter table public.sa_time_points drop constraint sa_time_points_id_check;
alter table public.sa_time_points add constraint sa_time_points_id_check check (id ~ '^time_point_[0-9]{4,}(_[0-9]{2,})?$');
alter table public.mwcp_node_media drop constraint mwcp_node_media_time_point_check;
alter table public.mwcp_node_media add constraint mwcp_node_media_time_point_check check ((time_point is null) or (time_point ~ '^time_point_[0-9]{4,}(_[0-9]{2,})?$'));
