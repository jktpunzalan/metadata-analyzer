// static/js/mdr.js
$(document).ready(function() {
    // Handle scan button click
    $('#scanButton').click(function() {
        const button = $(this);
        const status = $('#scanStatus');
        const currentProject = button.text().match(/Rescan (.+) Data/)[1];
        const projectId = button.data('project-id');

        button.prop('disabled', true);
        status.html('<div class="alert alert-info"><i class="fas fa-spinner fa-spin me-2"></i>Initializing scan...</div>');

        // Start the scan with proper JSON request
        $.ajax({
            url: '/scan',
            method: 'POST',
            contentType: 'application/json',
            data: JSON.stringify({ project_id: projectId }),
            success: function() {
                status.html('<div class="alert alert-success"><i class="fas fa-check me-2"></i>Scan completed successfully!</div>');
                setTimeout(function() {
                    location.reload();
                }, 1000);
            },
            error: function(xhr) {
                status.html('<div class="alert alert-danger"><i class="fas fa-exclamation-triangle me-2"></i>Error: ' +
                          (xhr.responseJSON?.error || 'Unknown error') + '</div>');
                button.prop('disabled', false);
            }
        });

        // Start progress monitoring
        startScanProgressMonitoring(currentProject, status);
    });

    // Function to monitor scan progress
    function startScanProgressMonitoring(projectName, statusElement) {
        let checkCount = 0;
        const maxChecks = 120; // Maximum 10 minutes of monitoring (5 second intervals)
        
        const progressInterval = setInterval(function() {
            checkCount++;
            
            // Check scan status with Celery task support
            $.ajax({
                url: `/api/scan-status/${projectName}`,
                method: 'GET',
                success: function(response) {
                    if (response.status === 'completed') {
                        clearInterval(progressInterval);
                        const tableCount = response.tables_processed || response.table_count || 0;
                        statusElement.html(`<div class="alert alert-success">
                            <i class="fas fa-check me-2"></i>Rescan Initiated. Check Celery Status
                            <div class="small mt-1">${response.message || `Found ${tableCount} tables`}</div>
                        </div>`);
                        $('#scanButton').prop('disabled', false);
                        setTimeout(function() {
                            location.reload();
                        }, 2000);
                    } else if (response.status === 'failed') {
                        clearInterval(progressInterval);
                        statusElement.html(`<div class="alert alert-danger">
                            <i class="fas fa-exclamation-triangle me-2"></i>Scan failed
                            <div class="small mt-1">${response.message || response.error || 'Unknown error occurred'}</div>
                        </div>`);
                        $('#scanButton').prop('disabled', false);
                    } else if (response.status === 'scanning' || response.status === 'pending') {
                        // Active task in progress
                        const current = response.current || 0;
                        const total = response.total || 100;
                        const progressPercent = total > 0 ? Math.round((current / total) * 100) : 0;
                        
                        // Function to truncate names
                        function truncateText(text, maxLength = 30) {
                            if (!text) return '';
                            if (text.length <= maxLength) return text;
                            return text.substring(0, maxLength) + '...';
                        }
                        
                        let progressText = `Scanning ${projectName} data`;
                        let detailText = response.message || 'Processing...';
                        
                        // Show current table/column being processed
                        if (response.current_table) {
                            const truncatedTableName = truncateText(response.current_table);
                            detailText = `Processing table: "${truncatedTableName}"`;
                        }
                        
                        if (response.current_column) {
                            const truncatedColumnName = truncateText(response.current_column);
                            detailText += ` - Column: ${truncatedColumnName}`;
                        }
                        
                        // Add progress info
                        if (total > 0 && current >= 0) {
                            detailText += ` (${current}/${total})`;
                        }
                        
                        const alertClass = response.status === 'pending' ? 'alert-warning' : 'alert-info';
                        const icon = response.status === 'pending' ? 'fas fa-clock' : 'fas fa-spinner fa-spin';
                        
                        statusElement.html(`<div class="alert ${alertClass}">
                            <i class="${icon} me-2"></i>${progressText}
                            <div class="small mt-1">${detailText}</div>
                            <div class="progress mt-2" style="height: 8px;">
                                <div class="progress-bar progress-bar-striped progress-bar-animated" 
                                     role="progressbar" style="width: ${Math.max(progressPercent, 5)}%"
                                     aria-valuenow="${progressPercent}" aria-valuemin="0" aria-valuemax="100">
                                    ${progressPercent}%
                                </div>
                            </div>
                        </div>`);
                    } else {
                        // Idle state or data already exists
                        if (response.status === 'idle') {
                            // No active task, ready to scan
                            clearInterval(progressInterval);
                            statusElement.html(`<div class="alert alert-secondary">
                                <i class="fas fa-info-circle me-2"></i>Ready to scan
                                <div class="small mt-1">${response.message || 'Click scan to begin'}</div>
                            </div>`);
                            $('#scanButton').prop('disabled', false);
                        } else {
                            // Unknown state, continue monitoring but show generic message
                            const dots = '.'.repeat((checkCount % 3) + 1);
                            statusElement.html(`<div class="alert alert-info">
                                <i class="fas fa-spinner fa-spin me-2"></i>Checking scan status${dots}
                                <div class="small mt-1">${response.message || 'Please wait...'}</div>
                            </div>`);
                        }
                    }
                },
                error: function(xhr) {
                    // Show error state but continue monitoring for a few more attempts
                    if (checkCount < 5) {
                        const dots = '.'.repeat((checkCount % 3) + 1);
                        statusElement.html(`<div class="alert alert-info">
                            <i class="fas fa-spinner fa-spin me-2"></i>Connecting to scan service${dots}
                            <div class="small mt-1">Please wait...</div>
                        </div>`);
                    } else {
                        clearInterval(progressInterval);
                        statusElement.html(`<div class="alert alert-warning">
                            <i class="fas fa-exclamation-triangle me-2"></i>Unable to monitor scan progress
                            <div class="small mt-1">The scan may still be running. Please refresh the page to check status.</div>
                        </div>`);
                        $('#scanButton').prop('disabled', false);
                    }
                }
            });
            
            // Stop monitoring after max attempts
            if (checkCount >= maxChecks) {
                clearInterval(progressInterval);
                statusElement.html(`<div class="alert alert-warning">
                    <i class="fas fa-clock me-2"></i>Scan is taking longer than expected
                    <div class="small mt-1">The background process may still be running. Please refresh the page to check status.</div>
                </div>`);
                $('#scanButton').prop('disabled', false);
            }
        }, 5000); // Check every 5 seconds
    }

    // Handle header project switching (auto-switch on dropdown change)
    $('#headerProjectSelect').change(function() {
        const projectName = $(this).val();
        if (!projectName) return;

        // Show loading state
        $(this).prop('disabled', true);
        
        $.ajax({
            url: '/api/switch-project',
            method: 'POST',
            contentType: 'application/json',
            data: JSON.stringify({project_name: projectName}),
            success: function() {
                location.reload();
            },
            error: function(xhr) {
                alert('Error switching project: ' + (xhr.responseJSON?.error || 'Unknown error'));
                // Re-enable dropdown on error
                $('#headerProjectSelect').prop('disabled', false);
            }
        });
    });

    // Handle new database modal
    $('#newProjectBtn').click(function() {
        $('#newProjectModal').modal('show');
    });

    // Handle delete database
    $('#deleteProjectBtn').click(function() {
        const selectedProject = $('#headerProjectSelect').val();
        if (!selectedProject) {
            alert('No database selected to delete');
            return;
        }

        // Show confirmation dialog
        const confirmed = confirm(`Are you sure you want to delete the database "${selectedProject}"?\n\nThis will permanently remove all metadata, tables, and columns associated with this database. This action cannot be undone.`);
        
        if (!confirmed) {
            return;
        }

        const button = $(this);
        const originalText = button.text();
        button.prop('disabled', true).text('Deleting...');

        // Get project ID first
        $.ajax({
            url: '/api/projects',
            method: 'GET',
            success: function(projects) {
                const project = projects.find(p => p.name === selectedProject);
                if (!project) {
                    alert('Project not found');
                    button.prop('disabled', false).text(originalText);
                    return;
                }

                // Delete the project
                $.ajax({
                    url: `/api/projects/${project.id}`,
                    method: 'DELETE',
                    success: function() {
                        alert(`Database "${selectedProject}" has been deleted successfully.`);
                        location.reload();
                    },
                    error: function(xhr) {
                        alert('Error deleting database: ' + (xhr.responseJSON?.error || 'Unknown error'));
                        button.prop('disabled', false).text(originalText);
                    }
                });
            },
            error: function() {
                alert('Error fetching database information');
                button.prop('disabled', false).text(originalText);
            }
        });
    });

    // Handle source type change in new project modal
    $('#sourceType').change(function() {
        const sourceType = $(this).val();
        $('#csvPathGroup').toggle(sourceType === 'csv');
        $('#sqlitePathGroup').toggle(sourceType === 'sqlite');
        $('#xlsxPathGroup').toggle(sourceType === 'xlsx');
    });

    // Handle file picker buttons
    $('#browseCsvFolder').click(function() {
        $('#csvFolderInput').click();
    });

    $('#browseSqliteFile').click(function() {
        $('#sqliteFileInput').click();
    });

    $('#browseXlsxFile').click(function() {
        $('#xlsxFileInput').click();
    });

    // Handle manual input toggle
    $('#toggleCsvManual').click(function() {
        const input = $('#csvPath');
        const isReadonly = input.prop('readonly');
        
        if (isReadonly) {
            input.prop('readonly', false);
            input.focus();
            $(this).text('Browse');
        } else {
            input.prop('readonly', true);
            $(this).text('Manual');
        }
    });

    $('#toggleSqliteManual').click(function() {
        const input = $('#sqlitePath');
        const isReadonly = input.prop('readonly');
        
        if (isReadonly) {
            input.prop('readonly', false);
            input.focus();
            $(this).text('Browse');
        } else {
            input.prop('readonly', true);
            $(this).text('Manual');
        }
    });

    $('#toggleXlsxManual').click(function() {
        const input = $('#xlsxPath');
        const isReadonly = input.prop('readonly');
        
        if (isReadonly) {
            input.prop('readonly', false);
            input.focus();
            $(this).text('Browse');
        } else {
            input.prop('readonly', true);
            $(this).text('Manual');
        }
    });

    // Handle folder selection for CSV projects
    $('#csvFolderInput').change(function(e) {
        const files = e.target.files;
        if (files.length > 0) {
            // Get the folder path from the first file
            const firstFile = files[0];
            const folderPath = firstFile.webkitRelativePath.split('/')[0];
            
            // Show user-friendly message about browser limitations
            let displayPath = folderPath;
            
            // Try to get a better path if available
            if (firstFile.webkitRelativePath) {
                const pathParts = firstFile.webkitRelativePath.split('/');
                if (pathParts.length > 1) {
                    displayPath = pathParts[0] + ' (selected folder)';
                }
            }
            
            $('#csvPath').val(displayPath);
            $('#csvPath').prop('readonly', true);
            $('#toggleCsvManual').text('Manual');
        }
    });

    // Handle file selection for SQLite projects
    $('#sqliteFileInput').change(function(e) {
        const files = e.target.files;
        if (files.length > 0) {
            const file = files[0];
            // Show user-friendly message about browser limitations
            let displayPath = file.name;
            
            // Try to get a better path if available
            if (file.webkitRelativePath) {
                displayPath = file.webkitRelativePath;
            }
            
            $('#sqlitePath').val(displayPath);
            $('#sqlitePath').prop('readonly', true);
            $('#toggleSqliteManual').text('Manual');
        }
    });

    // Handle file selection for XLSX projects
    $('#xlsxFileInput').change(function(e) {
        const files = e.target.files;
        if (files.length > 0) {
            const file = files[0];
            // Show user-friendly message about browser limitations
            let displayPath = file.name;
            
            // Try to get a better path if available
            if (file.webkitRelativePath) {
                displayPath = file.webkitRelativePath;
            }
            
            $('#xlsxPath').val(displayPath);
            $('#xlsxPath').prop('readonly', true);
            $('#toggleXlsxManual').text('Manual');
        }
    });

    // Handle create database
    $('#createProjectBtn').click(function() {
        const name = $('#projectName').val();
        const sourceType = $('#sourceType').val();
        const description = $('#projectDescription').val();
        
        if (!name || !sourceType) {
            alert('Please fill in all required fields');
            return;
        }

        let config = {};
        let pathToValidate = '';
        let pathType = '';
        
        if (sourceType === 'csv') {
            config.path = $('#csvPath').val();
            if (!config.path) {
                alert('Please select a CSV folder');
                return;
            }
            // Handle special case for browser-selected folders
            if (config.path.includes('(selected folder)')) {
                // Extract the folder name and inform user about manual path entry
                const folderName = config.path.replace(' (selected folder)', '');
                const manualPath = prompt(`Due to browser security restrictions, please enter the full path to the folder "${folderName}":`, `./data/${folderName}`);
                if (!manualPath) {
                    return;
                }
                config.path = manualPath;
            }
            pathToValidate = config.path;
            pathType = 'directory';
        } else if (sourceType === 'sqlite') {
            config.database_path = $('#sqlitePath').val();
            if (!config.database_path) {
                alert('Please select a SQLite database file');
                return;
            }
            // Handle special case for browser-selected files (only if it looks like just a filename)
            if (!config.database_path.includes('/') && !config.database_path.includes('\\') && !config.database_path.startsWith('./') && !config.database_path.startsWith('../')) {
                // Just a filename, ask for full path
                const manualPath = prompt(`Due to browser security restrictions, please enter the full path to the file "${config.database_path}":`, `./data/${config.database_path}`);
                if (!manualPath) {
                    return;
                }
                config.database_path = manualPath;
            }
            pathToValidate = config.database_path;
            pathType = 'file';
        } else if (sourceType === 'xlsx') {
            config.file_path = $('#xlsxPath').val();
            if (!config.file_path) {
                alert('Please select an Excel workbook file');
                return;
            }
            // Handle special case for browser-selected files (only if it looks like just a filename)
            if (!config.file_path.includes('/') && !config.file_path.includes('\\') && !config.file_path.startsWith('./') && !config.file_path.startsWith('../')) {
                // Just a filename, ask for full path
                const manualPath = prompt(`Due to browser security restrictions, please enter the full path to the file "${config.file_path}":`, `./data/${config.file_path}`);
                if (!manualPath) {
                    return;
                }
                config.file_path = manualPath;
            }
            pathToValidate = config.file_path;
            pathType = 'file';
        }

        // Validate path exists
        const createBtn = $('#createProjectBtn');
        createBtn.prop('disabled', true).html('<i class="fas fa-spinner fa-spin me-2"></i>Validating...');
        
        $.ajax({
            url: '/api/validate-path',
            method: 'POST',
            contentType: 'application/json',
            data: JSON.stringify({
                path: pathToValidate,
                source_type: sourceType
            }),
            success: function(response) {
                if (response.valid) {
                    // Use the validated absolute path
                    if (sourceType === 'csv') {
                        config.path = response.normalized_path || response.absolute_path || pathToValidate;
                    } else if (sourceType === 'sqlite') {
                        config.database_path = response.normalized_path || response.absolute_path || pathToValidate;
                    } else if (sourceType === 'xlsx') {
                        config.file_path = response.normalized_path || response.absolute_path || pathToValidate;
                    }
                    
                    // Create the project
                    $.ajax({
                        url: '/api/projects',
                        method: 'POST',
                        contentType: 'application/json',
                        data: JSON.stringify({
                            name: name,
                            source_type: sourceType,
                            config: config,
                            description: description
                        }),
                        success: function() {
                            alert('Database configuration saved successfully! Use the "Rescan Data" button to load your data.');
                            location.reload();
                        },
                        error: function(xhr) {
                            alert('Error creating database: ' + (xhr.responseJSON?.error || 'Unknown error'));
                        },
                        complete: function() {
                            createBtn.prop('disabled', false).html('<i class="fas fa-save me-2"></i>Save Configuration');
                        }
                    });
                } else {
                    alert('Path validation failed: ' + response.error);
                    createBtn.prop('disabled', false).html('<i class="fas fa-save me-2"></i>Save Configuration');
                }
            },
            error: function(xhr) {
                alert('Error validating path: ' + (xhr.responseJSON?.error || 'Unknown error'));
                createBtn.prop('disabled', false).html('<i class="fas fa-save me-2"></i>Save Configuration');
            }
        });
    });

    // Show description form on click
    $('.table-description, .column-description').click(function() {
        $(this).hide();
        $(this).siblings('.description-form').show();
    });

    // Handle description form submission
    $('.description-form').submit(function(e) {
        e.preventDefault();
        const form = $(this);
        const type = form.data('type');
        const data = {
            type: type,
            description: form.find('[name="description"]').val()
        };

        if (type === 'table') {
            data.id = form.find('[name="id"]').val();
        } else {
            data.table_id = form.find('[name="table_id"]').val();
            data.column_name = form.find('[name="column_name"]').val();
        }

        $.ajax({
            url: '/update_description',
            method: 'POST',
            contentType: 'application/json',
            data: JSON.stringify(data),
            success: function() {
                const description = data.description ||
                    (type === 'table' ? 'Click to add table description' : 'Click to add description');
                form.hide();
                form.siblings('p, span').text(description).show();
            },
            error: function(xhr) {
                alert('Error updating description: ' +
                      (xhr.responseJSON?.error || 'Unknown error'));
            }
        });
    });

    // Handle cancel button
    $('.cancel-edit').click(function() {
        const form = $(this).closest('form');
        form.hide();
        form.siblings('p, span').show();
    });

    // Add collapsible functionality for tables
    $('.table-entry h3').click(function() {
        $(this).closest('.table-entry').find('table').slideToggle();
    });

    // Initialize tooltips
    $('[data-toggle="tooltip"]').tooltip();
});