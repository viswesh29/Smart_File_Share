from django.contrib import admin
from file_manager.models import (
    ArchivedFile,
    DeletedFile,
    File,
    FileCategory,
    FileComment,
    FileLink,
    FileLock,
    FileTag,
    FileVersion,
    Folder,
    OperationLog,
    SearchHistory,
)

admin.site.register(FileCategory)
admin.site.register(FileTag)
admin.site.register(Folder)
admin.site.register(File)
admin.site.register(FileVersion)
admin.site.register(DeletedFile)
admin.site.register(FileLock)
admin.site.register(FileComment)
admin.site.register(ArchivedFile)
admin.site.register(FileLink)
admin.site.register(SearchHistory)
admin.site.register(OperationLog)
