package repository

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"io/fs"
	"strings"
	"testing"
	"testing/fstest"

	sqlmock "github.com/DATA-DOG/go-sqlmock"
	"github.com/Wei-Shaw/sub2api/migrations"
	"github.com/stretchr/testify/require"
)

func crlfFixtureChecksum(content string) string {
	sum := sha256.Sum256([]byte(strings.TrimSpace(content)))
	return hex.EncodeToString(sum[:])
}

func TestReleasedCRLFMigrationPairsMatchEmbeddedSQL(t *testing.T) {
	require.Len(t, releasedCRLFMigrationChecksums, 37)
	for name, pair := range releasedCRLFMigrationChecksums {
		t.Run(name, func(t *testing.T) {
			content, err := fs.ReadFile(migrations.FS, name)
			require.NoError(t, err)
			require.NotContains(t, string(content), "\r", "release must embed official LF bytes")
			require.Equal(t, pair[0], crlfFixtureChecksum(string(content)))
			require.Equal(t, pair[1], crlfFixtureChecksum(strings.ReplaceAll(string(content), "\n", "\r\n")))
			require.True(t, isMigrationChecksumCompatible(name, pair[1], pair[0]))
			require.False(t, isMigrationChecksumCompatible("unknown_"+name, pair[1], pair[0]))
			require.False(t, isMigrationChecksumCompatible(name, strings.Repeat("0", 64), pair[0]))
			require.False(t, isMigrationChecksumCompatible(name, pair[1], crlfFixtureChecksum(string(content)+"\n-- changed SQL")))
		})
	}
	content, err := fs.ReadFile(migrations.FS, "001_init.sql")
	require.NoError(t, err)
	require.Equal(t, "9ba0369779484625edcea7a7d1d4582397e31546db9149b05004990a3f16c630", crlfFixtureChecksum(string(content)))
	require.Equal(t, "fade7bb6dcaca61b99a93f6378f656e456d74a33e3a65aa703cae3626ec496f8", releasedCRLFMigrationChecksums["001_init.sql"][1])
}

func TestEmbeddedMigrationsUseLF(t *testing.T) {
	names, err := fs.Glob(migrations.FS, "*.sql")
	require.NoError(t, err)
	require.NotEmpty(t, names)
	for _, name := range names {
		content, err := fs.ReadFile(migrations.FS, name)
		require.NoError(t, err)
		require.NotContains(t, string(content), "\r", name)
	}
}

func TestApplyMigrationsFS_ReleasedCRLFUpgradeDoesNotRewriteOrReapply(t *testing.T) {
	content, err := fs.ReadFile(migrations.FS, "001_init.sql")
	require.NoError(t, err)
	pair := releasedCRLFMigrationChecksums["001_init.sql"]
	for _, fixture := range []struct {
		name     string
		checksum string
		content  []byte
		wantErr  bool
	}{
		{"official_lf_database", pair[0], content, false},
		{"released_crlf_database", pair[1], content, false},
		{"unknown_checksum", strings.Repeat("0", 64), content, true},
		{"modified_sql", pair[1], []byte(string(content) + "\n-- unrelated edit"), true},
	} {
		t.Run(fixture.name, func(t *testing.T) {
			db, mock, err := sqlmock.New()
			require.NoError(t, err)
			defer db.Close()
			mock.ExpectQuery("SELECT pg_try_advisory_lock").WithArgs(migrationsAdvisoryLockID).
				WillReturnRows(sqlmock.NewRows([]string{"locked"}).AddRow(true))
			mock.ExpectExec("CREATE TABLE IF NOT EXISTS schema_migrations").WillReturnResult(sqlmock.NewResult(0, 0))
			mock.ExpectQuery("SELECT EXISTS").WithArgs("schema_migrations").
				WillReturnRows(sqlmock.NewRows([]string{"exists"}).AddRow(true))
			mock.ExpectQuery("SELECT EXISTS").WithArgs("atlas_schema_revisions").
				WillReturnRows(sqlmock.NewRows([]string{"exists"}).AddRow(true))
			mock.ExpectQuery("SELECT COUNT").WillReturnRows(sqlmock.NewRows([]string{"count"}).AddRow(1))
			mock.ExpectQuery("SELECT checksum FROM schema_migrations").WithArgs("001_init.sql").
				WillReturnRows(sqlmock.NewRows([]string{"checksum"}).AddRow(fixture.checksum))
			mock.ExpectExec("SELECT pg_advisory_unlock").WithArgs(migrationsAdvisoryLockID).
				WillReturnResult(sqlmock.NewResult(0, 1))
			// No expectations for migration SQL or UPDATE/INSERT: either would fail.
			err = applyMigrationsFS(context.Background(), db, fstest.MapFS{
				"001_init.sql": &fstest.MapFile{Data: fixture.content},
			})
			if fixture.wantErr {
				require.ErrorContains(t, err, "checksum mismatch")
			} else {
				require.NoError(t, err)
			}
			require.NoError(t, mock.ExpectationsWereMet())
		})
	}
}
