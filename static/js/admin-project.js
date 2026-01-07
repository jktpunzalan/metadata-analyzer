// admin-project.js - Project creation and file browser handlers
$(document).ready(function() {
    // Source type change handler
    $('#sourceType').change(function() {
        const sourceType = $(this).val();
        
        // Hide all path groups
        $('#csvPathGroup, #sqlitePathGroup, #xlsxPathGroup').hide();
        
        // Show relevant path group
        if (sourceType === 'csv') {
            $('#csvPathGroup').show();
        } else if (sourceType === 'sqlite') {
            $('#sqlitePathGroup').show();
        } else if (sourceType === 'xlsx') {
            $('#xlsxPathGroup').show();
        }
    });
    
    // CSV Folder Browse Button
    $('#browseCsvFolder').click(function() {
        $('#csvFolderInput').click();
    });
    
    $('#csvFolderInput').change(function() {
        const files = this.files;
        if (files.length > 0) {
            const path = files[0].webkitRelativePath.split('/')[0];
            const fullPath = files[0].path || path;
            $('#csvPath').val(fullPath).prop('readonly', true);
        }
    });
    
    $('#toggleCsvManual').click(function() {
        const input = $('#csvPath');
        if (input.prop('readonly')) {
            input.prop('readonly', false).val('').focus();
            $(this).text('Browse');
        } else {
            input.prop('readonly', true);
            $(this).text('Manual');
        }
    });
    
    // SQLite File Browse Button
    $('#browseSqliteFile').click(function() {
        $('#sqliteFileInput').click();
    });
    
    $('#sqliteFileInput').change(function() {
        const files = this.files;
        if (files.length > 0) {
            const fullPath = files[0].path || files[0].name;
            $('#sqlitePath').val(fullPath).prop('readonly', true);
        }
    });
    
    $('#toggleSqliteManual').click(function() {
        const input = $('#sqlitePath');
        if (input.prop('readonly')) {
            input.prop('readonly', false).val('').focus();
            $(this).text('Browse');
        } else {
            input.prop('readonly', true);
            $(this).text('Manual');
        }
    });
    
    // XLSX File Browse Button
    $('#browseXlsxFile').click(function() {
        $('#xlsxFileInput').click();
    });
    
    $('#xlsxFileInput').change(function() {
        const files = this.files;
        if (files.length > 0) {
            const fullPath = files[0].path || files[0].name;
            $('#xlsxPath').val(fullPath).prop('readonly', true);
        }
    });
    
    $('#toggleXlsxManual').click(function() {
        const input = $('#xlsxPath');
        if (input.prop('readonly')) {
            input.prop('readonly', false).val('').focus();
            $(this).text('Browse');
        } else {
            input.prop('readonly', true);
            $(this).text('Manual');
        }
    });
    
    // Load Ollama models when AI tab is shown
    $('#ai-tab').on('shown.bs.tab', function() {
        loadOllamaModels();
    });
    
    // Load Ollama models function
    function loadOllamaModels() {
        $.ajax({
            url: '/api/ollama-models',
            method: 'GET',
            success: function(response) {
                if (response.success && response.models) {
                    const select = $('#aiModel');
                    select.empty();
                    
                    if (response.models.length === 0) {
                        select.append('<option value="">No models available</option>');
                    } else {
                        response.models.forEach(function(model) {
                            const selected = model === response.current ? 'selected' : '';
                            select.append(`<option value="${model}" ${selected}>${model}</option>`);
                        });
                    }
                } else {
                    console.error('Failed to load Ollama models:', response.error);
                }
            },
            error: function(xhr) {
                console.error('Error loading Ollama models:', xhr.responseJSON?.error || 'Unknown error');
                const select = $('#aiModel');
                select.empty().append('<option value="">Failed to load models</option>');
            }
        });
    }
    
    // Refresh models button (if exists)
    $('#refreshModelsBtn').click(function() {
        loadOllamaModels();
    });
});
