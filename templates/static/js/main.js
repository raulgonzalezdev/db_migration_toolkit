function toggleAccordion(id) {
    const element = document.getElementById(id);
    element.classList.toggle('hidden');
}

document.addEventListener('DOMContentLoaded', function () {
    const sourceForm = document.getElementById('source-form');
    const targetForm = document.getElementById('target-form');
    const connectionModal = document.getElementById('connection-modal');

    sourceForm.addEventListener('submit', async function (event) {
        event.preventDefault();
        await handleConnection(this, 'source');
    });

    targetForm.addEventListener('submit', async function (event) {
        event.preventDefault();
        await handleConnection(this, 'target');
    });

    async function handleConnection(form, dbSource) {
        connectionModal.classList.remove('hidden');
        const formData = new FormData(form);
        const dbType = formData.get('db_type');
        const host = formData.get('host');
        const port = formData.get('port');

        try {
            const response = await fetch('/get-schema-objects', {
                method: 'POST',
                body: formData
            });

            const responseText = await response.text();
            if (!response.ok) {
                try {
                    const errorData = JSON.parse(responseText);
                    throw new Error(errorData.error || `Connection failed with status: ${response.status}`);
                } catch(e) {
                    throw new Error(`Connection failed with status: ${response.status}: ${responseText}`);
                }
            }

            const data = JSON.parse(responseText);

            const connectionDetailsDiv = document.getElementById(`${dbSource}-connection-details`);
            const schemaObjectsDiv = document.getElementById(`${dbSource}-schema-objects`);

            let iconPath = 'static/icons/database.svg';
            if (dbType === 'postgresql') {
                iconPath = 'static/icons/postgresql.svg';
            } else if (dbType === 'mysql') {
                iconPath = 'static/icons/mysql.svg';
            }

            connectionDetailsDiv.innerHTML = `
                <div class="flex items-center">
                    <img src="${iconPath}" class="w-6 h-6 mr-2" alt="${dbType} icon">
                    <span>${host}:${port}</span>
                </div>
            `;
            connectionDetailsDiv.classList.remove('hidden');

            schemaObjectsDiv.innerHTML = data.html;
            initializeTreeView();

            const schemaSelect = document.getElementById('query_schema');
            if (data.schemas) {
                data.schemas.forEach(schema => {
                    if (![...schemaSelect.options].some(option => option.value === schema)) {
                        const option = document.createElement('option');
                        option.value = schema;
                        option.textContent = schema;
                        schemaSelect.appendChild(option);
                    }
                });
            }
        } catch (error) {
            console.error('Error:', error);
            alert(error.message);
        } finally {
            connectionModal.classList.add('hidden');
        }
    }
});

document.getElementById('compare-form').addEventListener('submit', async function(event) {
    event.preventDefault();
    const response = await fetch('/compare', {
        method: 'POST'
    });
    const html = await response.text();
    document.getElementById('comparison-results').innerHTML = html;
});

document.getElementById('query-form').addEventListener('submit', async function(event) {
    event.preventDefault();
    const formData = new FormData(this);
    try {
        const response = await fetch('/migrations/query', {
            method: 'POST',
            body: formData
        });
        const data = await response.json();

        const resultsDiv = document.getElementById('query-results');
        resultsDiv.innerHTML = '<table id="query-results-table" class="display" style="width:100%"></table>';

        $('#query-results-table').DataTable({
            columns: data.columns,
            data: data.data,
            paging: true,
            searching: true,
            ordering: true,
            info: true,
            destroy: true
        });
    } catch (error) {
        console.error('Error:', error);
        document.getElementById('query-results').innerHTML = `<div class='bg-red-100 border border-red-400 text-red-700 px-4 py-3 rounded relative' role='alert'><strong class='font-bold'>Error:</strong><span class='block sm:inline'> ${error}</span></div>`;
    }
});

function runMigrationCommand(command) {
    fetch(`/migrations/${command}`, {
        method: 'POST',
    })
    .then(response => response.text())
    .then(data => {
        document.getElementById('migration-results').innerHTML = data;
    })
    .catch(error => {
        console.error('Error:', error);
        document.getElementById('migration-results').innerHTML = `<p>Error: ${error}</p>`;
     });
 }
 
 function commitTransaction() {
     const activeTab = document.querySelector('.tab-content:not(.hidden)');
     if (!activeTab) {
         alert('No active database connection.');
         return;
     }
     const db_source = activeTab.id.includes('source') ? 'source' : 'target';
     
     const formData = new FormData();
     formData.append('db_source', db_source);
 
     fetch('/migrations/commit', {
         method: 'POST',
         body: formData
     })
     .then(response => response.text())
     .then(data => {
         alert(data);
     })
     .catch(error => {
         console.error('Error:', error);
         alert('An error occurred during commit.');
     });
 }
 
 function rollbackTransaction() {
     const activeTab = document.querySelector('.tab-content:not(.hidden)');
     if (!activeTab) {
         alert('No active database connection.');
         return;
     }
     const db_source = activeTab.id.includes('source') ? 'source' : 'target';
 
     const formData = new FormData();
     formData.append('db_source', db_source);
 
     fetch('/migrations/rollback', {
         method: 'POST',
         body: formData
     })
     .then(response => response.text())
     .then(data => {
         alert(data);
     })
     .catch(error => {
         console.error('Error:', error);
         alert('An error occurred during rollback.');
     });
 }

$(document).ready(function() {
    $('#query-results-table').DataTable();
});

document.getElementById('schema-filter').addEventListener('input', function() {
    const filterText = this.value.toLowerCase();
    const treeNodes = document.querySelectorAll('.tree-view li');

    treeNodes.forEach(node => {
        const nodeText = node.textContent.toLowerCase();
        if (nodeText.includes(filterText)) {
            node.style.display = '';
        } else {
            node.style.display = 'none';
        }
    });
});