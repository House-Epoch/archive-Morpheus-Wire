-- =============================================================================
-- Storage RLS Policies
-- Users can only manage files under their own project IDs
-- File path convention: {bucket}/{project_id}/{filename}
-- =============================================================================

-- Policy for all buckets: users can SELECT (read/download) their own files
CREATE POLICY "users_read_own_files" ON storage.objects FOR SELECT
    USING (
        bucket_id IN ('reference-images', 'storyboard-frames', 'uploads', 'checkpoint-images')
        AND (storage.foldername(name))[1] IN (
            SELECT id::text FROM projects WHERE user_id = auth.uid()
        )
    );

-- Policy for all buckets: users can INSERT (upload) to their own project folders
CREATE POLICY "users_upload_own_files" ON storage.objects FOR INSERT
    WITH CHECK (
        bucket_id IN ('reference-images', 'storyboard-frames', 'uploads', 'checkpoint-images')
        AND (storage.foldername(name))[1] IN (
            SELECT id::text FROM projects WHERE user_id = auth.uid()
        )
    );

-- Policy for all buckets: users can UPDATE their own files
CREATE POLICY "users_update_own_files" ON storage.objects FOR UPDATE
    USING (
        bucket_id IN ('reference-images', 'storyboard-frames', 'uploads', 'checkpoint-images')
        AND (storage.foldername(name))[1] IN (
            SELECT id::text FROM projects WHERE user_id = auth.uid()
        )
    );

-- Policy for all buckets: users can DELETE their own files
CREATE POLICY "users_delete_own_files" ON storage.objects FOR DELETE
    USING (
        bucket_id IN ('reference-images', 'storyboard-frames', 'uploads', 'checkpoint-images')
        AND (storage.foldername(name))[1] IN (
            SELECT id::text FROM projects WHERE user_id = auth.uid()
        )
    );

-- Service role (backend) bypasses RLS automatically
-- No additional policies needed for backend operations
