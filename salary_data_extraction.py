from tabula import read_pdf
import pandas as pd
import io
import PyPDF2
import os
from numpy import *

def reformat_page_df(df,rows_per_job):
    """
    Function to turn page dataframe outputs from read_pdf into a
    properly-formatted dataframe with one row per job
    
    Parameters
    ----------
    df : Pandas DataFrame
        Dataframe as it is formatted in the first element of the output of
        tabula-py's read_pdf method when applied to a page of UO salary data;
        e.g., something formatted like tabula-py.read_pdf(args)[0]
    
    rows_per_job : int
        Number of rows per job entry as it appears in the salary PDF, including
        the name row (for example, rows_per_job = 9 for the unclassifieds PDF
        from 11/1/2024)

    Returns
    -------
    A dataframe with one row per job entry in the page PDF and one column per
    field
    """
    # Identify the number of job entries in the dataframe
    njobs = df.iloc[:,0].value_counts()["JOB TYPE"]

    #print(f"njobs = {njobs}") # debugging only

    # Make an empty list to hold the single-entry dataframes
    page_dfs = []
    # Rare case: fewer than 5 job entries per page
    # This happens for two reasons: 1) there is a data entry that takes
    # up two lines, or 2) it's the last page
    # If there are no data entries that take up two lines, the following
    # if block doesn't do anything
    if njobs != 5:
        # Make deep copy of df
        page_df = df.copy()
        # Rearrange into two columns
        df2c = pd.concat((df.iloc[:,:2],df.iloc[:,2:].rename(columns={2:0,3:1})),
                         ignore_index=True).fillna("")
        # If the left column is the empty string, append whatever's in
        # the right column to the right column of the previous row (takes
        # care of multiline entries)
        extra_line_inds = []
        for i in range(len(df2c)):
            if df2c.iloc[i,0] == "":
                df2c.iloc[i-1,1] = " ".join([df2c.iloc[i-1,1],df2c.iloc[i,1]])
                extra_line_inds.append(i)
        # Delete the now-redundant rows
        df2c.drop(extra_line_inds,inplace=True)
        # At this point there should be 68 rows in df2c. Add blank cells to get
        # back to 72 rows:
        # (Ideally would also accommodate extra-long names that might span 3 or 4
        # cells, but that might be an edge case that never happens (haven't seen
        # any entries with names that long yet))

        # Where to insert the new rows (the new blank rows will be inserted
        # BEFORE each of these indices)
        insert_inds = [rows_per_job*njobs + (rows_per_job-1)*i for i in range(njobs)]
        blanks = [pd.DataFrame({0:"",1:""},index=[ind-1]) for ind in insert_inds]
        # Split the 2-column dataframe and insert the blank lines
        split_dfs = [df2c[:insert_inds[0]]] + \
            [pd.concat((blanks[i],df2c[insert_inds[i]:insert_inds[i+1]])) \
             for i in range(len(insert_inds)-1)] + \
             [pd.concat((blanks[-1],df2c[insert_inds[-1]:]))]
        df2c = pd.concat(split_dfs)
        df2c.reset_index(inplace=True,drop=True) 
        
        # put back in 4-column format
        page_df = pd.concat(
            (df2c.iloc[:rows_per_job*njobs,:],
             df2c.iloc[rows_per_job*njobs:,:].reset_index(drop=True).rename(columns={0:2,1:3})),axis=1)
        #print("\n ### page_df ###")
        #print(page_df)
    else:
        # don't need deep copy of df if njobs == 5
        page_df = df 
        #print("\n ### page_df ###")
        #print(page_df)
    rows_per_job = 9
    # For each entry:
    for i in range(njobs):
        # Extract the employee's name
        start = i*rows_per_job
        end = (i+1)*rows_per_job
        name = "".join(page_df.iloc[start].fillna(""))
        # Put the non-name information into a dataframe
        job_df = pd.concat(
            (page_df.iloc[start+1:end,:2],page_df.iloc[start+1:end,2:4].rename(columns={2:0,3:1})))
        job_df = job_df.T
        job_df.columns = job_df.iloc[0].values
        job_df.drop(index=0,axis=0,inplace=True)
        # Add the name as a column
        job_df.insert(loc=0,column="NAME",value=name)
        # Add to the single-entry dataframe list
        page_dfs.append(job_df)
    # Concatenate all the dataframes in the single-entry dataframe list
    return pd.concat(page_dfs)

def pdfpages(pdf):
    """
    Convenience method to compute the number of pages in a pdf
    """
    with open(pdf,"rb") as f:
        pdfReader = PyPDF2.PdfReader(f)
        npages = len(pdfReader.pages)
    return npages

def pdf_to_csvs(pdf,outdir,rows_per_job,pages_per_csv=30,npages="all_data"):
    """
    Convert a pdf file containing UO salary data to a series of CSV files

    Parameters
    ----------
    pdf : str
        Path to the pdf to be converted
    outdir : str
        Path to a directory where the csv file outputs will be stored
    rows_per_job : int
        Number of rows per job listing in the salary PDF. This differs
        between classified and unclassified staff, and between PDFs.
    pages_per_csv : int
        Number of pages of data to put into each CSV. Note that this doesn't
        necessarily translate to a consistent number of job listings per CSV,
        since some pages have fewer job listings than others.
    npages : int or str
        If an int is given, the method scrapes the number of pages provided,
        starting from the second page since the first page doesn't contain data.
        If "all_data" is given, scrapes all pages but the first page. 
    """
    if npages=="all_data":
        npages = pdfpages(pdf) - 1
    
    # UO salary PDF data (On a Mac, coordinates can be determined by opening the
    # pdf in Preview, opening the inspector, selecting the crop inspector, and
    # selecting a region with the square selection tool) 

    # x-coordinates of columns:
    cols = [156,356,443]
    # area of page where salary data is located:
    area = (103,0,723,612)

    # Determine the index ranges for the desired pages_per_pdf (Note this isn't
    # the same as the page numbers)
    quotient = npages//pages_per_csv
    page_index_ranges = [(pages_per_csv*i,pages_per_csv*(i+1)) for i in range(quotient)] \
        + [(quotient*pages_per_csv,npages)]
    for pir in page_index_ranges:
        dfs = []
        (i0,i1) = pir
        # Skip the first page since it doesn't contain salary data; add another
        # 1 to the index because pages are indexed from 1
        for p in range(i0+2,i1+2):
            dfs.append(
                reformat_page_df(
                    read_pdf(pdf,pages=p,area=area,columns=cols,
                             stream=True,pandas_options={"header":None})[0],
                    rows_per_job = rows_per_job))
        batch_df = pd.concat(dfs)
        pth = os.path.join(outdir,"pages_{:04d}-{:04d}.csv".format(i0+2,i1+1))
        batch_df.to_csv(pth,index=False)    

def aggregate_csvs(csvdir):
    """
    Convenience method to combine all the csvs in a directory
    into a DataFrame
    """
    csvs = [os.path.join(csvdir,item) for item in os.listdir(csvdir) \
            if item != ".DS_Store"]
    dfs = [pd.read_csv(csv) for csv in csvs]
    return pd.concat(dfs)