from flask import Flask, request, jsonify, render_template, send_from_directory
import pandas as pd
import matplotlib
matplotlib.use('Agg')  # Use non-interactive backend
import matplotlib.pyplot as plt
import os
from werkzeug.utils import secure_filename
import json

app = Flask(__name__)

# Configuration
UPLOAD_FOLDER = 'uploads'
STATIC_FOLDER = 'static'
ALLOWED_EXTENSIONS = {'csv'}

# Create directories if they don't exist
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(STATIC_FOLDER, exist_ok=True)

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['STATIC_FOLDER'] = STATIC_FOLDER

# Global variable to store current CSV file path
current_csv_file = None

def allowed_file(filename):
    """Check if file has allowed extension"""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/')
def index():
    """Home route with API documentation"""
    return """
    <h1>Dynamic Data Visualization Flask API</h1>
    <h2>Available Endpoints:</h2>
    <ul>
        <li><strong>POST /upload_csv</strong> - Upload CSV file</li>
        <li><strong>GET /get_columns</strong> - Get column names from uploaded CSV</li>
        <li><strong>POST /plot</strong> - Generate plot with specified columns and graph type</li>
        <li><strong>GET /graph</strong> - View the generated plot</li>
    </ul>
    <h2>Usage Instructions:</h2>
    <ol>
        <li>Upload a CSV file using POST to /upload_csv</li>
        <li>Get available columns using GET /get_columns</li>
        <li>Generate a plot using POST to /plot with JSON data</li>
        <li>View the plot at /graph</li>
    </ol>
    """

@app.route('/upload_csv', methods=['POST'])
def upload_csv():
    """Upload CSV file endpoint"""
    global current_csv_file
    
    if 'file' not in request.files:
        return jsonify({'error': 'No file part in request'}), 400
    
    file = request.files['file']
    
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400
    
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        current_csv_file = filepath
        
        # Validate CSV by trying to read it
        try:
            df = pd.read_csv(filepath)
            return jsonify({
                'message': 'File uploaded successfully',
                'filename': filename,
                'rows': len(df),
                'columns': len(df.columns)
            }), 200
        except Exception as e:
            return jsonify({'error': f'Invalid CSV file: {str(e)}'}), 400
    
    return jsonify({'error': 'Invalid file type. Only CSV files are allowed.'}), 400

@app.route('/get_columns', methods=['GET'])
def get_columns():
    """Get column names from uploaded CSV with data overview"""
    global current_csv_file
    
    if not current_csv_file or not os.path.exists(current_csv_file):
        return jsonify({'error': 'No CSV file uploaded or file not found'}), 404
    
    try:
        # Read only first few rows to get structure quickly
        df_sample = pd.read_csv(current_csv_file, nrows=100)
        
        # Get full row count efficiently
        with open(current_csv_file, 'r') as f:
            total_rows = sum(1 for line in f) - 1  # Subtract header
        
        columns = df_sample.columns.tolist()
        
        # Analyze column types and provide insights
        column_info = {}
        for col in columns:
            dtype = str(df_sample[col].dtype)
            unique_count = df_sample[col].nunique()
            column_info[col] = {
                'type': dtype,
                'unique_values': unique_count,
                'sample_values': df_sample[col].dropna().head(3).tolist()
            }
        
        # Sample data for preview
        sample_data = df_sample.head(5).to_dict('records')
        
        return jsonify({
            'columns': columns,
            'column_info': column_info,
            'sample_data': sample_data,
            'total_rows': total_rows,
            'recommendations': {
                'categorical_columns': [col for col, info in column_info.items() 
                                      if info['type'] == 'object' and info['unique_values'] < 50],
                'numeric_columns': [col for col, info in column_info.items() 
                                  if info['type'] in ['int64', 'float64']],
                'high_cardinality': [col for col, info in column_info.items() 
                                   if info['unique_values'] > 100]
            }
        }), 200
    except Exception as e:
        return jsonify({'error': f'Error reading CSV file: {str(e)}'}), 500

@app.route('/plot', methods=['POST'])
def plot_graph():
    """Generate plot based on selected columns and graph type with data filtering"""
    global current_csv_file
    
    if not current_csv_file or not os.path.exists(current_csv_file):
        return jsonify({'error': 'No CSV file uploaded or file not found'}), 404
    
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({'error': 'No JSON data provided'}), 400
        
        x_column = data.get('x_column')
        y_column = data.get('y_column')
        graph_type = data.get('graph_type', 'line')
        
        # New filtering parameters with smart defaults for cleaner graphs
        sample_size = data.get('sample_size', 100)  # Reduced default to 100 rows for cleaner graphs
        filter_column = data.get('filter_column')
        filter_values = data.get('filter_values', [])  # List of values to filter by
        top_n = data.get('top_n', 10)  # Reduced to top 10 categories for readability
        quick_sample = data.get('quick_sample', False)  # Quick 10-row sample for testing
        
        if not x_column or not y_column:
            return jsonify({'error': 'Both x_column and y_column must be specified'}), 400
        
        # Read CSV file with smart defaults for cleaner visualization
        try:
            if quick_sample:
                # Quick 10-row sample for testing/demo
                df = pd.read_csv(current_csv_file, nrows=10)
                sample_size = 10
            else:
                # Smart reading: start with smaller sample for better visualization
                initial_rows = min(sample_size * 3, 500)  # Read 3x sample size or max 500
                df = pd.read_csv(current_csv_file, nrows=initial_rows)
        except Exception as e:
            return jsonify({'error': f'Error reading CSV file: {str(e)}'}), 500
        
        # Validate columns exist
        if x_column not in df.columns:
            return jsonify({'error': f'Column "{x_column}" not found in CSV'}), 400
        if y_column not in df.columns:
            return jsonify({'error': f'Column "{y_column}" not found in CSV'}), 400
        
        # Apply filters if specified
        original_rows = len(df)
        if filter_column and filter_values and filter_column in df.columns:
            df = df[df[filter_column].isin(filter_values)]
            if len(df) == 0:
                return jsonify({'error': 'No data remains after filtering'}), 400
        
        # Sample data if it's still too large (skip if using quick_sample)
        if not quick_sample and len(df) > sample_size:
            df = df.sample(n=sample_size, random_state=42)
        
        # Handle categorical data intelligently with cleaner defaults
        def prepare_categorical_data(column_name, limit_categories=True):
            if df[column_name].dtype == 'object' and limit_categories:
                # For categorical data, get top N most frequent values (reduced for clarity)
                value_counts = df[column_name].value_counts().head(top_n)
                # Filter dataframe to only include top categories
                filtered_df = df[df[column_name].isin(value_counts.index)]
                return filtered_df, value_counts
            return df, None
        
        # Create the plot with space-themed styling
        plt.figure(figsize=(14, 10))
        plt.style.use('dark_background')
        
        plot_df = df.copy()
        
        if graph_type.lower() == 'bar' and df[x_column].dtype == 'object':
            # Special handling for categorical bar charts
            plot_df, value_counts = prepare_categorical_data(x_column)
            
            if value_counts is not None:
                plt.bar(range(len(value_counts)), value_counts.values, 
                       color='#00d4ff', alpha=0.8, edgecolor='#ff6b35', linewidth=2)
                plt.xticks(range(len(value_counts)), value_counts.index, 
                          rotation=45, ha='right', fontsize=10)
                plt.ylabel('Count', fontsize=12, color='white')
            else:
                plt.bar(plot_df[x_column], plot_df[y_column], 
                       color='#00d4ff', alpha=0.8, edgecolor='#ff6b35', linewidth=2)
                
        elif graph_type.lower() == 'line':
            # For line plots with categorical x-axis, use index
            if df[x_column].dtype == 'object':
                plt.plot(range(len(plot_df)), plot_df[y_column], 
                        marker='o', linewidth=3, color='#00d4ff', 
                        markerfacecolor='#ff6b35', markersize=8, alpha=0.9)
                # Show fewer x-axis labels for cleaner look
                step = max(1, len(plot_df) // 8)  # Show max 8 labels
                plt.xticks(range(0, len(plot_df), step), 
                          plot_df[x_column].iloc[::step], rotation=45, ha='right')
            else:
                plt.plot(plot_df[x_column], plot_df[y_column], 
                        marker='o', linewidth=3, color='#00d4ff', 
                        markerfacecolor='#ff6b35', markersize=8, alpha=0.9)
                
        elif graph_type.lower() == 'scatter':
            # Limit scatter plot points for clean visualization
            if len(plot_df) > 50:  # Reduced from 2000 to 50 for cleaner scatter plots
                plot_df = plot_df.sample(n=50, random_state=42)
            
            if df[x_column].dtype == 'object':
                # Convert categorical to numeric for scatter
                categories = plot_df[x_column].unique()
                cat_mapping = {cat: i for i, cat in enumerate(categories)}
                x_data = plot_df[x_column].map(cat_mapping)
                plt.scatter(x_data, plot_df[y_column], alpha=0.7, s=60, c='#00d4ff', 
                           edgecolors='#ff6b35', linewidth=1)
                plt.xticks(range(len(categories)), categories, rotation=45, ha='right')
            else:
                plt.scatter(plot_df[x_column], plot_df[y_column], alpha=0.7, s=60, 
                           c='#00d4ff', edgecolors='#ff6b35', linewidth=1)
                
        elif graph_type.lower() == 'histogram':
            if df[x_column].dtype in ['int64', 'float64']:
                # Cleaner histogram with fewer bins
                bins = min(15, len(plot_df)//5)  # Reduced bins for clarity
                plt.hist(plot_df[x_column], bins=bins, alpha=0.8, 
                        color='#00d4ff', edgecolor='#ff6b35', linewidth=2)
                plt.ylabel('Frequency', fontsize=12, color='white')
            else:
                # Categorical histogram - show top categories only
                plot_df, value_counts = prepare_categorical_data(x_column)
                if value_counts is not None:
                    plt.bar(range(len(value_counts)), value_counts.values, 
                           color='#00d4ff', alpha=0.8, edgecolor='#ff6b35', linewidth=2)
                    plt.xticks(range(len(value_counts)), value_counts.index, 
                              rotation=45, ha='right')
                    plt.ylabel('Count', fontsize=12, color='white')
                    
        elif graph_type.lower() == 'area':
            if df[x_column].dtype == 'object':
                x_data = range(len(plot_df))
                plt.fill_between(x_data, plot_df[y_column], alpha=0.7, color='#00d4ff')
                # Show fewer x-axis labels for clarity
                step = max(1, len(plot_df) // 5)  # Show max 5 labels
                plt.xticks(range(0, len(plot_df), step), 
                          plot_df[x_column].iloc[::step], rotation=45, ha='right')
            else:
                plt.fill_between(plot_df[x_column], plot_df[y_column], alpha=0.7, color='#00d4ff')
        else:
            return jsonify({'error': f'Unsupported graph type: {graph_type}. Supported: line, scatter, bar, area, histogram'}), 400
        
        plt.xlabel(x_column, fontsize=12, color='white')
        if graph_type.lower() not in ['histogram']:
            plt.ylabel(y_column, fontsize=12, color='white')
            
        # Enhanced title with cleaner data info
        data_info = f"(Top {len(plot_df)} rows"
        if len(plot_df) < original_rows:
            data_info += f" of {original_rows:,}"
        if quick_sample:
            data_info += " - Quick Sample"
        data_info += ")"
        
        plt.title(f'🚀 {graph_type.title()}: {y_column} vs {x_column} {data_info}', 
                 fontsize=14, color='#00d4ff', pad=20)
        plt.grid(True, alpha=0.2, color='white')
        plt.tight_layout()
        
        # Save the plot
        plot_path = os.path.join(app.config['STATIC_FOLDER'], 'plot.png')
        plt.savefig(plot_path, dpi=300, bbox_inches='tight', facecolor='#0f0f23')
        plt.close()  # Close the figure to free memory
        
        return jsonify({
            'message': 'Plot generated successfully',
            'plot_url': '/graph',
            'graph_type': graph_type,
            'x_column': x_column,
            'y_column': y_column,
            'data_info': {
                'rows_plotted': len(plot_df),
                'original_rows': original_rows,
                'filtered': len(plot_df) < original_rows,
                'sampled': sample_size < original_rows,
                'quick_sample': quick_sample
            }
        }), 200
        
    except Exception as e:
        return jsonify({'error': f'Error generating plot: {str(e)}'}), 500

@app.route('/graph')
def view_graph():
    """Display the generated plot"""
    plot_path = os.path.join(app.config['STATIC_FOLDER'], 'plot.png')
    
    if not os.path.exists(plot_path):
        return "<h1>No plot available</h1><p>Please generate a plot first using the /plot endpoint.</p>"
    
    return render_template('graph.html')

@app.route('/static/<filename>')
def serve_static(filename):
    """Serve static files"""
    return send_from_directory(app.config['STATIC_FOLDER'], filename)

@app.route('/quick_plot', methods=['POST'])
def quick_plot():
    """Generate a quick plot using only the first 10 rows - perfect for testing"""
    global current_csv_file
    
    if not current_csv_file or not os.path.exists(current_csv_file):
        return jsonify({'error': 'No CSV file uploaded or file not found'}), 404
    
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({'error': 'No JSON data provided'}), 400
        
        x_column = data.get('x_column')
        y_column = data.get('y_column')
        graph_type = data.get('graph_type', 'bar')
        
        if not x_column or not y_column:
            return jsonify({'error': 'Both x_column and y_column must be specified'}), 400
        
        # Read only first 10 rows
        df = pd.read_csv(current_csv_file, nrows=10)
        
        # Validate columns exist
        if x_column not in df.columns:
            return jsonify({'error': f'Column "{x_column}" not found in CSV'}), 400
        if y_column not in df.columns:
            return jsonify({'error': f'Column "{y_column}" not found in CSV'}), 400
        
        # Create the plot with space-themed styling
        plt.figure(figsize=(12, 8))
        plt.style.use('dark_background')
        
        if graph_type.lower() == 'bar':
            if df[x_column].dtype == 'object':
                # Categorical bar chart
                value_counts = df[x_column].value_counts()
                plt.bar(range(len(value_counts)), value_counts.values, 
                       color='#00d4ff', alpha=0.8, edgecolor='#ff6b35', linewidth=2)
                plt.xticks(range(len(value_counts)), value_counts.index, rotation=45, ha='right')
                plt.ylabel('Count', fontsize=12, color='white')
            else:
                plt.bar(df[x_column], df[y_column], color='#00d4ff', alpha=0.8, 
                       edgecolor='#ff6b35', linewidth=2)
                       
        elif graph_type.lower() == 'line':
            if df[x_column].dtype == 'object':
                plt.plot(range(len(df)), df[y_column], marker='o', linewidth=3, 
                        color='#00d4ff', markerfacecolor='#ff6b35', markersize=10, alpha=0.9)
                plt.xticks(range(len(df)), df[x_column], rotation=45, ha='right')
            else:
                plt.plot(df[x_column], df[y_column], marker='o', linewidth=3, 
                        color='#00d4ff', markerfacecolor='#ff6b35', markersize=10, alpha=0.9)
                        
        elif graph_type.lower() == 'scatter':
            if df[x_column].dtype == 'object':
                x_data = range(len(df))
                plt.scatter(x_data, df[y_column], alpha=0.8, s=100, c='#00d4ff', 
                           edgecolors='#ff6b35', linewidth=2)
                plt.xticks(range(len(df)), df[x_column], rotation=45, ha='right')
            else:
                plt.scatter(df[x_column], df[y_column], alpha=0.8, s=100, c='#00d4ff', 
                           edgecolors='#ff6b35', linewidth=2)
        else:
            return jsonify({'error': f'Supported types for quick plot: bar, line, scatter'}), 400
        
        plt.xlabel(x_column, fontsize=12, color='white')
        if graph_type.lower() != 'bar' or df[x_column].dtype != 'object':
            plt.ylabel(y_column, fontsize=12, color='white')
            
        plt.title(f'🚀 Quick {graph_type.title()}: {y_column} vs {x_column} (First 10 Rows)', 
                 fontsize=14, color='#00d4ff', pad=20)
        plt.grid(True, alpha=0.2, color='white')
        plt.tight_layout()
        
        # Save the plot
        plot_path = os.path.join(app.config['STATIC_FOLDER'], 'plot.png')
        plt.savefig(plot_path, dpi=300, bbox_inches='tight', facecolor='#0f0f23')
        plt.close()
        
        return jsonify({
            'message': 'Quick plot generated successfully using first 10 rows',
            'plot_url': '/graph',
            'graph_type': graph_type,
            'x_column': x_column,
            'y_column': y_column,
            'rows_used': len(df)
        }), 200
        
    except Exception as e:
        return jsonify({'error': f'Error generating quick plot: {str(e)}'}), 500

# Additional endpoint for data exploration
@app.route('/explore/<column_name>')
def explore_column(column_name):
    """Explore a specific column to understand its data distribution"""
    global current_csv_file
    
    if not current_csv_file or not os.path.exists(current_csv_file):
        return jsonify({'error': 'No CSV file uploaded or file not found'}), 404
    
    try:
        # Read sample of data
        df_sample = pd.read_csv(current_csv_file, nrows=1000)
        
        if column_name not in df_sample.columns:
            return jsonify({'error': f'Column "{column_name}" not found'}), 404
        
        column_data = df_sample[column_name]
        
        analysis = {
            'column_name': column_name,
            'data_type': str(column_data.dtype),
            'total_values': len(column_data),
            'null_values': column_data.isnull().sum(),
            'unique_values': column_data.nunique()
        }
        
        if column_data.dtype == 'object':
            # Categorical analysis
            value_counts = column_data.value_counts().head(20)
            analysis.update({
                'top_values': value_counts.to_dict(),
                'recommendation': 'Good for bar charts, filtering'
            })
        else:
            # Numerical analysis
            analysis.update({
                'min_value': float(column_data.min()) if not column_data.empty else None,
                'max_value': float(column_data.max()) if not column_data.empty else None,
                'mean_value': float(column_data.mean()) if not column_data.empty else None,
                'recommendation': 'Good for line plots, scatter plots, histograms'
            })
        
        return jsonify(analysis), 200
        
    except Exception as e:
        return jsonify({'error': f'Error exploring column: {str(e)}'}), 500

@app.route('/filter_options/<column_name>')
def get_filter_options(column_name):
    """Get unique values for a column to use as filter options"""
    global current_csv_file
    
    if not current_csv_file or not os.path.exists(current_csv_file):
        return jsonify({'error': 'No CSV file uploaded or file not found'}), 404
    
    try:
        # Read sample to get unique values
        df_sample = pd.read_csv(current_csv_file, nrows=2000)
        
        if column_name not in df_sample.columns:
            return jsonify({'error': f'Column "{column_name}" not found'}), 404
        
        unique_values = df_sample[column_name].dropna().unique().tolist()
        
        # Limit to prevent overwhelming response
        if len(unique_values) > 100:
            # For large categorical data, show most frequent values
            value_counts = df_sample[column_name].value_counts().head(50)
            unique_values = value_counts.index.tolist()
        
        return jsonify({
            'column_name': column_name,
            'unique_values': unique_values,
            'total_unique': len(unique_values),
            'data_type': str(df_sample[column_name].dtype)
        }), 200
        
    except Exception as e:
        return jsonify({'error': f'Error getting filter options: {str(e)}'}), 500
@app.route('/reset', methods=['POST'])
def reset():
    """Reset the application by clearing uploaded files"""
    global current_csv_file
    
    try:
        # Remove uploaded CSV files
        if os.path.exists(UPLOAD_FOLDER):
            for file in os.listdir(UPLOAD_FOLDER):
                os.remove(os.path.join(UPLOAD_FOLDER, file))
        
        # Remove generated plots
        plot_path = os.path.join(STATIC_FOLDER, 'plot.png')
        if os.path.exists(plot_path):
            os.remove(plot_path)
        
        current_csv_file = None
        
        return jsonify({'message': 'Application reset successfully'}), 200
    except Exception as e:
        return jsonify({'error': f'Error resetting application: {str(e)}'}), 500

@app.route('/status')
def status():
    """Get current application status"""
    global current_csv_file
    
    return jsonify({
        'csv_uploaded': current_csv_file is not None and os.path.exists(current_csv_file),
        'current_file': os.path.basename(current_csv_file) if current_csv_file else None,
        'plot_exists': os.path.exists(os.path.join(STATIC_FOLDER, 'plot.png'))
    })

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)